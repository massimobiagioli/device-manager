"""Celery tasks for device ingest, command dispatch and periodic maintenance.

The domain logic stays in ``IngestWorker`` and ``CommandDispatcher`` so the
retry/DLQ, validation, idempotency and rate-limit semantics are shared with the
existing tests and the in-memory integration harness.
"""

from __future__ import annotations

import base64
import binascii
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from celery.signals import beat_init, worker_process_init, worker_shutdown
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.celery_app import (
    COMMAND_TASK_NAME,
    COMMAND_TIMEOUT_SWEEP_TASK_NAME,
    FLEET_SAMPLE_TASK_NAME,
    INGEST_TASK_NAME,
    OFFLINE_SWEEP_TASK_NAME,
    RETENTION_PRUNE_TASK_NAME,
    STATS_ROLLUPS_TASK_NAME,
    WORKER_HEARTBEAT_TASK_NAME,
    build_broker_url,
    celery_app,
)
from app.clock import Clock, utcnow
from app.commands.dispatcher import CommandDispatcher
from app.commands.service import command_timeout_sweep as perform_command_timeout_sweep
from app.config import Settings, get_settings
from app.logging import configure_logging, get_logger, sanitize_text
from app.messaging.mqtt import MqttPublisher, PahoMqttPublisher
from app.messaging.rabbitmq import Delivery, RabbitMQTransport
from app.messaging.worker import IngestWorker
from app.persistence.session import create_db_engine, create_session_factory
from app.state.service import (
    offline_sweep as perform_offline_sweep,
)
from app.state.service import (
    update_worker_heartbeat,
)
from app.stats.service import (
    prune_retention,
    recompute_fleet_rollups,
    recompute_message_rollups,
    record_fleet_sample,
)

logger = get_logger(__name__)

SendTask = Callable[[str, dict[str, Any], float | None], Any]
PublishRetry = Callable[[bytes, int, dict[str, Any]], None]
PublishDlq = Callable[[bytes, dict[str, Any]], None]


def encode_body(body: bytes) -> str:
    return base64.b64encode(body).decode("ascii")


def decode_body(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"), validate=True)


def safe_headers(headers: dict[str, Any] | None) -> dict[str, Any]:
    return {
        str(key): value
        for key, value in (headers or {}).items()
        if isinstance(value, (str, int, float, bool)) or value is None
    }


def send_celery_task(
    settings: Settings,
    task_name: str,
    kwargs: dict[str, Any],
    countdown: float | None = None,
) -> Any:
    options: dict[str, Any] = {"queue": settings.celery_queue}
    if countdown is not None and countdown > 0:
        options["countdown"] = countdown
    return celery_app.send_task(task_name, kwargs=kwargs, **options)


def publish_raw_retry(
    settings: Settings,
    body: bytes,
    attempt: int,
    headers: dict[str, Any],
) -> None:
    """Publish to the durable RabbitMQ retry queue (TTL dead-letters to ingest)."""
    transport = RabbitMQTransport(settings)
    try:
        transport.connect(timeout=settings.queue_health_timeout_s)
        transport.publish_retry(body, attempt, headers)
    finally:
        transport.close()


def publish_raw_dlq(settings: Settings, body: bytes, headers: dict[str, Any]) -> None:
    transport = RabbitMQTransport(settings)
    try:
        transport.connect(timeout=settings.queue_health_timeout_s)
        transport.publish_dlq(body, headers)
    finally:
        transport.close()


class TaskOps(Protocol):
    def ack(self, delivery_tag: int | None) -> None: ...


class IngestTaskOps:
    """Map IngestWorker retry/DLQ/ack calls onto Celery and RabbitMQ.

    Celery acknowledges the task after the handler returns. Transient failures
    are republished to the existing RabbitMQ retry queues (TTL dead-letters
    back to ``dm.ingest``) so delays stay broker-side and do not block a Celery
    worker with ETA tasks; permanent failures go to the raw ``dm.ingest.dlq``.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        routing_key: str,
        publish_retry: PublishRetry,
        publish_dlq: PublishDlq,
    ) -> None:
        self.settings = settings
        self.routing_key = routing_key
        self._publish_retry = publish_retry
        self._publish_dlq = publish_dlq

    def ack(self, delivery_tag: int | None) -> None:
        # Celery acknowledges the task after the handler returns successfully.
        return None

    def publish_retry(self, body: bytes, attempt: int, headers: dict[str, Any]) -> None:
        self._publish_retry(body, attempt, safe_headers(headers))

    def publish_dlq(self, body: bytes, headers: dict[str, Any]) -> None:
        self._publish_dlq(body, safe_headers(headers))


class CommandTaskOps:
    """Map CommandDispatcher ack/nack onto Celery task completion/retry."""

    def __init__(
        self,
        settings: Settings,
        *,
        body_b64: str,
        routing_key: str,
        headers: dict[str, Any],
        send_task: SendTask,
    ) -> None:
        self.settings = settings
        self.body_b64 = body_b64
        self.routing_key = routing_key
        self.headers = headers
        self._send_task = send_task

    def ack(self, delivery_tag: int | None) -> None:
        return None

    def nack(self, delivery_tag: int | None, *, requeue: bool = True) -> None:
        if not requeue:
            return
        # CommandDispatcher already applied its bounded backoff before nack.
        self._send_task(
            COMMAND_TASK_NAME,
            {
                "body_b64": self.body_b64,
                "routing_key": self.routing_key,
                "headers": self.headers,
            },
            0.0,
        )


@dataclass
class TaskRuntime:
    settings: Settings
    session_factory: sessionmaker[Session]
    ingest_worker: IngestWorker
    command_dispatcher: CommandDispatcher
    publisher: MqttPublisher
    clock: Clock = utcnow
    engine: Engine | None = None
    dlq_depth: Callable[[], int] | None = None

    def close(self) -> None:
        self.publisher.close()
        if self.engine is not None:
            self.engine.dispose()


_runtime: TaskRuntime | None = None


def build_runtime(settings: Settings | None = None, *, clock: Clock = utcnow) -> TaskRuntime:
    settings = settings or get_settings()
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    # Each Celery child process needs its own MQTT client id; otherwise a
    # second connection would disconnect the first publisher from the broker.
    publisher_settings = settings.model_copy(
        update={
            "mqtt_client_id": (f"{settings.mqtt_client_id}-pid{os.getpid()}-{uuid.uuid4().hex[:8]}")
        }
    )
    publisher = PahoMqttPublisher(publisher_settings)
    return TaskRuntime(
        settings=settings,
        session_factory=session_factory,
        ingest_worker=IngestWorker(session_factory, settings, publisher, clock=clock),
        command_dispatcher=CommandDispatcher(session_factory, settings, publisher, clock=clock),
        publisher=publisher,
        clock=clock,
        engine=engine,
        dlq_depth=lambda: RabbitMQTransport.queue_depth(settings, settings.ingest_dlq),
    )


def get_runtime() -> TaskRuntime:
    global _runtime
    if _runtime is None:
        settings = get_settings()
        configure_logging(settings.log_level)
        _runtime = build_runtime(settings)
    return _runtime


def set_runtime(runtime: TaskRuntime | None) -> None:
    global _runtime
    _runtime = runtime


def reset_runtime() -> None:
    global _runtime
    runtime = _runtime
    _runtime = None
    if runtime is not None:
        runtime.close()


def process_ingest_message(
    runtime: TaskRuntime,
    *,
    body_b64: str,
    routing_key: str,
    headers: dict[str, Any] | None = None,
    ops: IngestTaskOps | None = None,
) -> None:
    try:
        body = decode_body(body_b64)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        logger.info(
            "celery ingest task rejected: invalid body encoding",
            extra={
                "event": "celery_task_rejected",
                "task": INGEST_TASK_NAME,
                "error": sanitize_text(str(exc))[:200],
            },
        )
        return
    delivery_headers = safe_headers(headers)
    effective_ops = ops or IngestTaskOps(
        runtime.settings,
        routing_key=routing_key,
        publish_retry=lambda raw, attempt, raw_headers: publish_raw_retry(
            runtime.settings, raw, attempt, raw_headers
        ),
        publish_dlq=lambda raw, raw_headers: publish_raw_dlq(runtime.settings, raw, raw_headers),
    )
    delivery = Delivery(body=body, routing_key=routing_key, headers=delivery_headers)
    runtime.ingest_worker.process_delivery(delivery, effective_ops)


def process_command_message(
    runtime: TaskRuntime,
    *,
    body_b64: str,
    routing_key: str,
    headers: dict[str, Any] | None = None,
    ops: CommandTaskOps | None = None,
) -> None:
    try:
        body = decode_body(body_b64)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        logger.info(
            "celery command task rejected: invalid body encoding",
            extra={
                "event": "celery_task_rejected",
                "task": COMMAND_TASK_NAME,
                "error": sanitize_text(str(exc))[:200],
            },
        )
        return
    delivery_headers = safe_headers(headers)
    effective_ops = ops or CommandTaskOps(
        runtime.settings,
        body_b64=body_b64,
        routing_key=routing_key,
        headers=delivery_headers,
        send_task=lambda name, kwargs, countdown: send_celery_task(
            runtime.settings, name, kwargs, countdown
        ),
    )
    delivery = Delivery(body=body, routing_key=routing_key, headers=delivery_headers)
    runtime.command_dispatcher.process_delivery(delivery, effective_ops)


@celery_app.task(
    name=INGEST_TASK_NAME,
    acks_late=True,
    acks_on_failure_or_timeout=False,
)
def ingest_message_task(
    body_b64: str,
    routing_key: str,
    headers: dict[str, Any] | None = None,
) -> None:
    process_ingest_message(
        get_runtime(),
        body_b64=body_b64,
        routing_key=routing_key,
        headers=headers,
    )


@celery_app.task(
    name=COMMAND_TASK_NAME,
    acks_late=True,
    acks_on_failure_or_timeout=False,
)
def dispatch_command_task(
    body_b64: str,
    routing_key: str,
    headers: dict[str, Any] | None = None,
) -> None:
    process_command_message(
        get_runtime(),
        body_b64=body_b64,
        routing_key=routing_key,
        headers=headers,
    )


def run_worker_heartbeat(runtime: TaskRuntime) -> None:
    with runtime.session_factory() as session:
        try:
            update_worker_heartbeat(session, runtime.settings, now=runtime.clock())
        except Exception:
            session.rollback()
            raise


def run_offline_sweep(runtime: TaskRuntime) -> list[Any]:
    with runtime.session_factory() as session:
        try:
            return perform_offline_sweep(session, runtime.settings, now=runtime.clock())
        except Exception:
            session.rollback()
            raise


def run_command_timeout_sweep(runtime: TaskRuntime) -> Any:
    with runtime.session_factory() as session:
        try:
            return perform_command_timeout_sweep(
                session,
                runtime.settings,
                now=runtime.clock(),
            )
        except Exception:
            session.rollback()
            raise


def run_stats_rollups(runtime: TaskRuntime) -> tuple[int, int]:
    with runtime.session_factory() as session:
        try:
            now = runtime.clock()
            messages = recompute_message_rollups(session, runtime.settings, now=now)
            fleet = recompute_fleet_rollups(session, runtime.settings, now=now)
            return messages, fleet
        except Exception:
            session.rollback()
            raise


def run_fleet_sample(runtime: TaskRuntime) -> Any:
    dlq_depth = 0
    if runtime.dlq_depth is not None:
        try:
            dlq_depth = int(runtime.dlq_depth())
        except Exception:
            dlq_depth = 0
    with runtime.session_factory() as session:
        try:
            return record_fleet_sample(
                session,
                runtime.settings,
                now=runtime.clock(),
                dlq_depth=dlq_depth,
            )
        except Exception:
            session.rollback()
            raise


def run_retention_prune(runtime: TaskRuntime) -> Any:
    with runtime.session_factory() as session:
        try:
            return prune_retention(session, runtime.settings, now=runtime.clock())
        except Exception:
            session.rollback()
            raise


@celery_app.task(name=WORKER_HEARTBEAT_TASK_NAME)
def worker_heartbeat_task() -> None:
    run_worker_heartbeat(get_runtime())


@celery_app.task(name=OFFLINE_SWEEP_TASK_NAME)
def offline_sweep_task() -> list[str]:
    return [str(item) for item in run_offline_sweep(get_runtime())]


@celery_app.task(name=COMMAND_TIMEOUT_SWEEP_TASK_NAME)
def command_timeout_sweep_task() -> dict[str, int]:
    result = run_command_timeout_sweep(get_runtime())
    return {"timed_out": len(result.timed_out)}


@celery_app.task(name=STATS_ROLLUPS_TASK_NAME)
def stats_rollups_task() -> dict[str, int]:
    messages, fleet = run_stats_rollups(get_runtime())
    return {"messages": messages, "fleet": fleet}


@celery_app.task(name=FLEET_SAMPLE_TASK_NAME)
def fleet_sample_task() -> None:
    run_fleet_sample(get_runtime())


@celery_app.task(name=RETENTION_PRUNE_TASK_NAME)
def retention_prune_task() -> None:
    run_retention_prune(get_runtime())


@worker_process_init.connect
def _init_worker_process(**kwargs: Any) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    build_broker_url(settings, strict=True)
    reset_runtime()


@beat_init.connect
def _init_beat_process(**kwargs: Any) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    build_broker_url(settings, strict=True)


@worker_shutdown.connect
def _shutdown_worker_process(**kwargs: Any) -> None:
    reset_runtime()
