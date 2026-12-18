from __future__ import annotations

import base64
import json

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

import app.messaging.worker as worker_module
from app.celery_app import (
    COMMAND_TASK_NAME,
    INGEST_TASK_NAME,
    build_broker_url,
    build_celery_config,
    create_celery_app,
)
from app.commands.dispatcher import CommandDispatcher
from app.ingest_gateway import IngestGateway
from app.messaging.rabbitmq import Delivery
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, FleetSampleMinute, Message, WorkerHeartbeat
from app.tasks import (
    CommandTaskOps,
    IngestTaskOps,
    TaskRuntime,
    encode_body,
    process_command_message,
    process_ingest_message,
    run_command_timeout_sweep,
    run_fleet_sample,
    run_offline_sweep,
    run_retention_prune,
    run_stats_rollups,
    run_worker_heartbeat,
)
from tests.support import enroll_envelope


def _count(session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _runtime(settings, session_factory, publisher, clock, *, dlq_depth=None) -> TaskRuntime:
    return TaskRuntime(
        settings=settings,
        session_factory=session_factory,
        ingest_worker=IngestWorker(session_factory, settings, publisher, clock=clock),
        command_dispatcher=CommandDispatcher(session_factory, settings, publisher, clock=clock),
        publisher=publisher,
        clock=clock,
        dlq_depth=dlq_depth,
    )


class _GatewayOps:
    def __init__(self) -> None:
        self.acked: list[int | None] = []
        self.nacked: list[tuple[int | None, bool]] = []

    def ack(self, delivery_tag: int | None) -> None:
        self.acked.append(delivery_tag)

    def nack(self, delivery_tag: int | None, *, requeue: bool = True) -> None:
        self.nacked.append((delivery_tag, requeue))


def test_celery_config_uses_tls_single_durable_queue_and_beat_schedule(settings) -> None:
    configured = settings.model_copy(
        update={
            "queue_username": "dm-worker",
            "queue_password": SecretStr("p@ss/word"),
            "queue_vhost": "/dm",
            "queue_host": "magicbox.local",
            "queue_port": 5671,
            "queue_tls_enabled": True,
        }
    )
    url = build_broker_url(configured)
    assert url == "amqps://dm-worker:p%40ss%2Fword@magicbox.local:5671/%2Fdm"

    config = build_celery_config(configured)
    assert config["broker_url"] == url
    assert config["broker_transport_options"] == {"confirm_publish": True}
    assert config["broker_use_ssl"]["ca_certs"] == configured.queue_tls_ca_path
    assert config["task_default_queue"] == "dm.celery"
    assert "dm.celery" in [queue.name for queue in config["task_queues"]]
    assert all(queue.durable for queue in config["task_queues"])
    assert config["task_acks_late"] is True
    assert config["task_reject_on_worker_lost"] is True
    assert config["task_ignore_result"] is True
    assert config["accept_content"] == ["json"]
    assert config["enable_utc"] is True

    beat = config["beat_schedule"]
    assert set(beat) == {
        "worker-heartbeat",
        "offline-sweep",
        "command-timeout-sweep",
        "stats-rollups",
        "fleet-sample",
        "retention-prune",
    }
    assert beat["worker-heartbeat"]["schedule"] == float(settings.worker_health_interval_s)
    assert beat["stats-rollups"]["schedule"] == float(settings.rollup_interval_s)
    assert beat["retention-prune"]["task"] == "device_manager.retention_prune"
    assert beat["worker-heartbeat"]["options"]["queue"] == "dm.celery"

    app = create_celery_app(configured)
    assert app.conf.broker_url == url
    assert app.conf.task_default_queue == "dm.celery"


def test_celery_broker_url_local_http_and_missing_credentials(settings) -> None:
    local = settings.model_copy(
        update={
            "queue_host": "localhost",
            "queue_port": 5672,
            "queue_tls_enabled": False,
            "queue_username": "dm-worker",
            "queue_password": SecretStr("local-secret"),
        }
    )
    local_url = build_broker_url(local)
    assert local_url.startswith("amqp://dm-worker:local-secret@localhost:5672/")
    local_config = build_celery_config(local)
    assert "broker_use_ssl" not in local_config

    with pytest.raises(RuntimeError, match="credentials"):
        build_broker_url(settings)

    remote_without_tls = settings.model_copy(
        update={"queue_host": "magicbox.local", "queue_tls_enabled": False}
    )
    with pytest.raises(RuntimeError, match="TLS"):
        build_broker_url(remote_without_tls)


def test_gateway_forwards_raw_deliveries_to_celery_and_acks_after_publish(settings) -> None:
    sent: list[tuple[str, dict]] = []

    def send_task(task_name: str, kwargs: dict) -> None:
        sent.append((task_name, kwargs))

    gateway = IngestGateway(settings, send_task=send_task)
    ops = _GatewayOps()
    delivery = Delivery(
        body=b'{"hello":"world"}',
        routing_key="dm.v1.enroll",
        headers={"x-dm-original-topic": "dm.v1.enroll", "x-custom": 3, "ignore": {"nested": 1}},
        delivery_tag=7,
    )
    assert gateway.forward(INGEST_TASK_NAME, delivery, ops) is True
    assert ops.acked == [7]
    assert ops.nacked == []
    assert gateway.forwarded == 1
    assert gateway.failed is False

    task_name, kwargs = sent[0]
    assert task_name == INGEST_TASK_NAME
    assert kwargs["routing_key"] == "dm.v1.enroll"
    assert kwargs["headers"] == {"x-dm-original-topic": "dm.v1.enroll", "x-custom": 3}
    assert base64.b64decode(kwargs["body_b64"]) == b'{"hello":"world"}'

    command_delivery = Delivery(
        body=b'{"command_id":"11111111-1111-4111-8111-111111111111"}',
        routing_key=settings.commands_queue,
        delivery_tag=8,
    )
    assert gateway.forward(COMMAND_TASK_NAME, command_delivery, ops) is True
    assert ops.acked == [7, 8]
    assert sent[1][0] == COMMAND_TASK_NAME
    assert sent[1][1]["routing_key"] == settings.commands_queue


def test_gateway_nacks_without_acking_when_celery_publish_fails(settings) -> None:
    def failing_send(task_name: str, kwargs: dict) -> None:
        raise RuntimeError("broker unavailable")

    gateway = IngestGateway(settings, send_task=failing_send)
    ops = _GatewayOps()
    delivery = Delivery(body=b"{}", routing_key="dm.v1.enroll", delivery_tag=9)
    assert gateway.forward(INGEST_TASK_NAME, delivery, ops) is False
    assert ops.acked == []
    assert ops.nacked == [(9, True)]
    assert gateway.failed is True
    assert gateway.forwarded == 0


def test_ingest_task_processes_enrollment_and_permanent_errors_without_retry(
    settings, session_factory, robotfile, clock, publisher
) -> None:
    runtime = _runtime(settings, session_factory, publisher, clock)
    retries: list[tuple[bytes, int, dict]] = []
    dlq: list[tuple[bytes, dict]] = []
    ops = IngestTaskOps(
        settings,
        routing_key="dm.v1.enroll",
        publish_retry=lambda body, attempt, headers: retries.append((body, attempt, headers)),
        publish_dlq=lambda body, headers: dlq.append((body, headers)),
    )
    envelope = enroll_envelope("celery-device-001", robotfile.canonical)
    body = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    process_ingest_message(
        runtime,
        body_b64=encode_body(body),
        routing_key="dm.v1.enroll",
        headers={"x-dm-original-topic": "dm.v1.enroll"},
        ops=ops,
    )
    assert retries == []
    assert dlq == []
    assert len(publisher.published) == 1
    assert publisher.published[0][1]["status"] == "accepted"
    with session_factory() as session:
        assert _count(session, Device) == 1
        assert _count(session, Message) == 1

    process_ingest_message(
        runtime,
        body_b64=encode_body(b"{not-json"),
        routing_key="dm.v1.enroll",
        ops=ops,
    )
    assert retries == []
    assert dlq == []
    assert len(publisher.published) == 1


def test_ingest_task_retry_headers_backoff_and_dlq_mapping(
    settings, session_factory, robotfile, clock, publisher, monkeypatch
) -> None:
    runtime = _runtime(settings, session_factory, publisher, clock)
    retries: list[tuple[bytes, int, dict]] = []
    dlq: list[tuple[bytes, dict]] = []
    ops = IngestTaskOps(
        settings,
        routing_key="dm.v1.enroll",
        publish_retry=lambda body, attempt, headers: retries.append((body, attempt, headers)),
        publish_dlq=lambda body, headers: dlq.append((body, headers)),
    )
    envelope = enroll_envelope("celery-retry-001", robotfile.canonical)
    body = json.dumps(envelope, separators=(",", ":")).encode("utf-8")

    def always_fails(session, envelope_arg, settings_arg, *, now=None):
        raise RuntimeError("transient database hiccup")

    monkeypatch.setattr(worker_module, "enroll", always_fails)
    process_ingest_message(
        runtime,
        body_b64=encode_body(body),
        routing_key="dm.v1.enroll",
        headers={"x-dm-original-topic": "dm.v1.enroll"},
        ops=ops,
    )
    assert len(retries) == 1
    assert dlq == []
    retry_body, attempt, retry_headers = retries[0]
    assert attempt == 1
    assert retry_body == body
    assert retry_headers["x-dm-retry-count"] == 1
    assert retry_headers["x-dm-original-topic"] == "dm.v1.enroll"
    assert "transient database hiccup" in retry_headers["x-dm-last-error"]

    process_ingest_message(
        runtime,
        body_b64=encode_body(body),
        routing_key="dm.v1.enroll",
        headers={"x-dm-original-topic": "dm.v1.enroll", "x-dm-retry-count": 2},
        ops=ops,
    )
    assert len(retries) == 1
    assert len(dlq) == 1
    dlq_body, dlq_headers = dlq[0]
    assert dlq_body == body
    assert dlq_headers["x-dm-attempts"] == 3
    assert "transient database hiccup" in dlq_headers["x-dm-dlq-reason"]
    with session_factory() as session:
        assert _count(session, Device) == 0


def test_command_task_wrapper_and_celery_retry_mapping(
    settings, session_factory, clock, publisher
) -> None:
    runtime = _runtime(settings, session_factory, publisher, clock)
    seen: list[tuple[bytes, str, dict]] = []

    class FakeDispatcher:
        def process_delivery(self, delivery, ops) -> None:
            seen.append((delivery.body, delivery.routing_key, delivery.headers))
            ops.ack(delivery.delivery_tag)

    runtime.command_dispatcher = FakeDispatcher()  # type: ignore[assignment]

    def run_process(body: bytes, *, ops=None) -> None:
        process_command_message(
            runtime,
            body_b64=encode_body(body),
            routing_key=settings.commands_queue,
            headers={"x-dm-source": "test"},
            ops=ops,
        )

    # Invalid JSON is passed to the dispatcher which logs/acks it (domain test covers
    # parsing); wrapper preserves exact body, routing key and headers.
    run_process(b'{"command_id":"bad"}')
    assert seen[-1] == (
        b'{"command_id":"bad"}',
        settings.commands_queue,
        {"x-dm-source": "test"},
    )

    sent: list[tuple[str, dict, float | None]] = []
    command_ops = CommandTaskOps(
        settings,
        body_b64=encode_body(b'{"command_id":"abc"}'),
        routing_key=settings.commands_queue,
        headers={"x-dm-source": "test"},
        send_task=lambda name, kwargs, countdown: sent.append((name, kwargs, countdown)),
    )
    command_ops.ack(1)
    command_ops.nack(1, requeue=False)
    assert sent == []
    command_ops.nack(1, requeue=True)
    assert sent == [
        (
            COMMAND_TASK_NAME,
            {
                "body_b64": encode_body(b'{"command_id":"abc"}'),
                "routing_key": settings.commands_queue,
                "headers": {"x-dm-source": "test"},
            },
            0.0,
        )
    ]


def test_celery_periodic_wrappers_update_heartbeat_and_samples(
    settings, session_factory, clock, publisher
) -> None:
    runtime = _runtime(settings, session_factory, publisher, clock, dlq_depth=lambda: 3)
    run_worker_heartbeat(runtime)
    with session_factory() as session:
        heartbeat = session.get(WorkerHeartbeat, settings.worker_id)
        assert heartbeat is not None
        assert heartbeat.last_seen_at == clock.current
        assert heartbeat.status == "running"

    assert run_offline_sweep(runtime) == []
    timeout_result = run_command_timeout_sweep(runtime)
    assert timeout_result.timed_out == []
    messages, fleet = run_stats_rollups(runtime)
    assert (messages, fleet) == (0, 0)
    sample = run_fleet_sample(runtime)
    assert sample.dlq_depth == 3
    with session_factory() as session:
        assert _count(session, FleetSampleMinute) == 1
    run_retention_prune(runtime)


def test_ingest_celery_task_entrypoint_uses_configured_runtime(
    settings, session_factory, robotfile, clock, publisher
) -> None:
    from app.tasks import ingest_message_task, set_runtime

    runtime = _runtime(settings, session_factory, publisher, clock)
    set_runtime(runtime)
    try:
        envelope = enroll_envelope("celery-eager-001", robotfile.canonical)
        body = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
        result = ingest_message_task.apply(
            kwargs={
                "body_b64": encode_body(body),
                "routing_key": "dm.v1.enroll",
                "headers": {"x-dm-original-topic": "dm.v1.enroll"},
            }
        )
        assert result.successful() is True
        assert publisher.published[0][1]["status"] == "accepted"
        with session_factory() as session:
            assert _count(session, Device) == 1
    finally:
        set_runtime(None)


def test_run_ingest_gateway_forwards_and_stops(settings) -> None:
    import threading

    from app.ingest_gateway import run_ingest_gateway

    stop = threading.Event()
    sent: list[tuple[str, dict]] = []
    acked: list[int | None] = []

    class FakeChannel:
        def __init__(self) -> None:
            self.declared: list[tuple[str, bool]] = []

        def queue_declare(self, *, queue: str, durable: bool = False) -> None:
            self.declared.append((queue, durable))

    class FakeTransport:
        def __init__(self) -> None:
            self.channel = FakeChannel()
            self.callbacks: tuple | None = None
            self.delivered = False
            self.closed = False
            self.connected = False
            self.declare_topology_called = False

        def connect(self) -> None:
            self.connected = True

        def declare_topology(self) -> None:
            self.declare_topology_called = True

        def start_consuming(self, on_message, on_command=None) -> None:
            self.callbacks = (on_message, on_command)

        def process_events(self, timeout: float = 1.0) -> None:
            if self.delivered or self.callbacks is None:
                return
            self.delivered = True
            delivery = Delivery(
                body=b'{"heartbeat":true}',
                routing_key="dm.v1.device/up/heartbeat",
                headers={"x-dm-original-topic": "dm.v1.device/up/heartbeat"},
                delivery_tag=41,
            )
            self.callbacks[0](delivery, self)
            stop.set()

        def ack(self, delivery_tag: int | None) -> None:
            acked.append(delivery_tag)

        def nack(self, delivery_tag: int | None, *, requeue: bool = True) -> None:
            return None

        def close(self) -> None:
            self.closed = True

    transport = FakeTransport()
    run_ingest_gateway(
        settings,
        transport=transport,  # type: ignore[arg-type]
        send_task=lambda name, kwargs: sent.append((name, kwargs)),
        ensure_queue=None,
        stop_event=stop,
    )
    assert transport.connected is True
    assert transport.declare_topology_called is True
    assert transport.channel.declared == [("dm.celery", True)]
    assert acked == [41]
    assert sent[0][0] == "device_manager.ingest_message"
    assert base64.b64decode(sent[0][1]["body_b64"]) == b'{"heartbeat":true}'
    assert transport.closed is True


def test_build_runtime_uses_process_unique_mqtt_client_id(settings) -> None:
    from app.tasks import build_runtime

    runtime = build_runtime(settings)
    try:
        client_id = runtime.publisher._settings.mqtt_client_id  # type: ignore[attr-defined]
        assert client_id != settings.mqtt_client_id
        assert client_id.startswith(f"{settings.mqtt_client_id}-pid")
    finally:
        runtime.close()
