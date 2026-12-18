"""Ingress relay: raw MQTT-bridge queue deliveries -> Celery tasks.

RabbitMQ's MQTT bridge publishes device uplinks into the durable raw queue
``dm.ingest`` (and the API publishes command ids into ``dm.commands``). Celery
cannot consume those non-Celery payloads directly, so this small stateless
relay consumes both raw queues and republishes each delivery as a JSON Celery
task on ``dm.celery``. A raw delivery is acknowledged only after the Celery
publish succeeded, preserving at-least-once delivery.
"""

from __future__ import annotations

import base64
import signal
import threading
from collections.abc import Callable
from types import FrameType
from typing import Any

from app.celery_app import COMMAND_TASK_NAME, INGEST_TASK_NAME, celery_app
from app.config import Settings, get_settings
from app.logging import configure_logging, get_logger, sanitize_text
from app.messaging.rabbitmq import Delivery, QueueOps, RabbitMQTransport

logger = get_logger(__name__)

SendTask = Callable[[str, dict[str, Any]], Any]
EnsureQueue = Callable[[], None]


def _safe_headers(headers: dict[str, Any] | None) -> dict[str, Any]:
    return {
        str(key): value
        for key, value in (headers or {}).items()
        if isinstance(value, (str, int, float, bool)) or value is None
    }


class IngestGateway:
    """Consumes raw ingress queues and forwards them as Celery tasks."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: RabbitMQTransport | None = None,
        send_task: SendTask | None = None,
        ensure_queue: EnsureQueue | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport or RabbitMQTransport(settings)
        self._send_task = send_task or self._default_send_task
        self._ensure_queue = ensure_queue
        self.failed = False
        self.forwarded = 0

    def _default_send_task(self, task_name: str, kwargs: dict[str, Any]) -> Any:
        return celery_app.send_task(
            task_name,
            kwargs=kwargs,
            queue=self.settings.celery_queue,
        )

    def ensure_destination_queue(self) -> None:
        if self._ensure_queue is not None:
            self._ensure_queue()
            return
        self.transport.channel.queue_declare(queue=self.settings.celery_queue, durable=True)

    def connect(self) -> None:
        self.transport.connect()
        self.transport.declare_topology()
        self.ensure_destination_queue()

    def forward(self, task_name: str, delivery: Delivery, ops: QueueOps) -> bool:
        kwargs = {
            "body_b64": base64.b64encode(delivery.body).decode("ascii"),
            "routing_key": delivery.routing_key,
            "headers": _safe_headers(delivery.headers),
        }
        try:
            self._send_task(task_name, kwargs)
        except Exception as exc:
            self.failed = True
            logger.error(
                "gateway task publish failed; raw delivery requeued",
                extra={
                    "event": "gateway_forward_failed",
                    "task": task_name,
                    "routing_key": delivery.routing_key,
                    "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
                },
            )
            try:
                ops.nack(delivery.delivery_tag, requeue=True)
            except Exception as nack_exc:
                logger.error(
                    "gateway failed to nack raw delivery",
                    extra={
                        "event": "gateway_nack_failed",
                        "error": sanitize_text(f"{type(nack_exc).__name__}: {nack_exc}")[:300],
                    },
                )
            return False
        ops.ack(delivery.delivery_tag)
        self.failed = False
        self.forwarded += 1
        logger.info(
            "gateway delivery forwarded to celery",
            extra={
                "event": "gateway_forwarded",
                "task": task_name,
                "routing_key": delivery.routing_key,
            },
        )
        return True

    def _on_message(self, delivery: Delivery, ops: QueueOps) -> None:
        self.forward(INGEST_TASK_NAME, delivery, ops)

    def _on_command(self, delivery: Delivery, ops: QueueOps) -> None:
        self.forward(COMMAND_TASK_NAME, delivery, ops)

    def process_events(self, timeout: float = 1.0) -> None:
        self.transport.process_events(timeout=timeout)

    def close(self) -> None:
        self.transport.close()


def run_ingest_gateway(
    settings: Settings,
    *,
    transport: RabbitMQTransport | None = None,
    send_task: SendTask | None = None,
    ensure_queue: EnsureQueue | None = None,
    stop_event: threading.Event | None = None,
) -> None:
    """Run the relay reconnect loop until stopped."""
    configure_logging(settings.log_level)
    gateway = IngestGateway(
        settings,
        transport=transport,
        send_task=send_task,
        ensure_queue=ensure_queue,
    )
    stop = stop_event or threading.Event()
    if stop_event is None:

        def _handle_signal(signum: int, frame: FrameType | None) -> None:
            logger.info(
                "gateway stop signal received",
                extra={"event": "gateway_stop", "signal": signum},
            )
            stop.set()

        signal.signal(signal.SIGTERM, _handle_signal)
        signal.signal(signal.SIGINT, _handle_signal)

    reconnect_delay = 1.0
    logger.info(
        "ingest gateway starting",
        extra={
            "event": "gateway_start",
            "celery_queue": settings.celery_queue,
            "ingest_queue": settings.ingest_queue,
            "commands_queue": settings.commands_queue,
        },
    )
    try:
        while not stop.is_set():
            try:
                gateway.connect()
                gateway.transport.start_consuming(gateway._on_message, gateway._on_command)
                reconnect_delay = 1.0
                logger.info(
                    "ingest gateway connected",
                    extra={"event": "gateway_connected"},
                )
                while not stop.is_set():
                    gateway.process_events(timeout=1.0)
                    if gateway.failed:
                        raise RuntimeError("celery task publish failed")
            except Exception as exc:
                if stop.is_set():
                    break
                logger.warning(
                    "ingest gateway queue error; retrying",
                    extra={
                        "event": "gateway_queue_error",
                        "error": sanitize_text(f"{type(exc).__name__}: {exc}")[:300],
                        "retry_in_s": reconnect_delay,
                    },
                )
                gateway.close()
                stop.wait(reconnect_delay)
                reconnect_delay = min(reconnect_delay * 2, 30.0)
    finally:
        gateway.close()
        logger.info(
            "ingest gateway stopped",
            extra={"event": "gateway_stop", "forwarded": gateway.forwarded},
        )


def main() -> None:
    run_ingest_gateway(get_settings())


if __name__ == "__main__":
    main()
