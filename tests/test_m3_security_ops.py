from __future__ import annotations

import base64
import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.commands.dispatcher import CommandDispatcher
from app.commands.service import create_command
from app.config import Settings
from app.main import create_app
from app.messaging.dlq import DLQSummary, MemoryDLQStore
from app.messaging.worker import IngestWorker
from app.persistence.models import Command, Message
from tests.support import (
    BusPublisher,
    InMemoryMqttBroker,
    MemoryCommandPublisher,
    MemoryDeviceTransport,
    MemoryQueue,
    enroll_envelope,
    heartbeat_envelope,
)


def _auth_settings(settings) -> Settings:
    return settings.model_copy(
        update={
            "api_auth_enabled": True,
            "api_auth_username": "operator",
            "api_auth_password": SecretStr("test-operator-pass"),
        }
    )


_CSRF_HEADERS = {"X-Device-Manager-CSRF": "1"}
_OPERATOR_AUTH = ("operator", "test-operator-pass")


def test_basic_auth_protects_console_and_api_but_keeps_health_public(
    settings, session_factory, clock, command_queue
) -> None:
    auth_settings = _auth_settings(settings)
    app = create_app(
        auth_settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        for path in ("/health", "/health/live", "/health/ready"):
            response = client.get(path)
            assert response.status_code == 200, (path, response.text)
        for path in ("/", "/api/v1/devices", "/api/v1/ops/dlq", "/docs"):
            response = client.get(path)
            assert response.status_code == 401, (path, response.text)
            assert response.json()["code"] == "unauthorized"
            assert "basic" in response.headers["www-authenticate"].lower()
        wrong = client.get("/api/v1/devices", auth=("operator", "wrong"))
        assert wrong.status_code == 401
        good = client.get("/api/v1/devices", auth=_OPERATOR_AUTH)
        assert good.status_code == 200
        docs = client.get("/docs", auth=_OPERATOR_AUTH)
        assert docs.status_code == 200
        # Malformed/non-ASCII Basic credentials must return 401, never 500.
        for raw in (b"\xff\xff:pass", "üser:päss".encode()):
            encoded = base64.b64encode(raw).decode()
            response = client.get("/api/v1/devices", headers={"Authorization": f"Basic {encoded}"})
            assert response.status_code == 401


def test_issued_by_uses_authenticated_basic_principal(
    settings, session_factory, robotfile, clock, command_queue, caplog
) -> None:
    from tests.test_commands import _robotfile_with_command, _seed_online

    auth_settings = _auth_settings(settings)
    descriptor = _robotfile_with_command(robotfile)
    device_id, _, _, _ = _seed_online(
        session_factory, auth_settings, descriptor, clock, hardware_uid="esp32-auth-0001"
    )
    app = create_app(
        auth_settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        command_publisher=MemoryCommandPublisher(command_queue),
        clock=clock,
        run_startup_migrations=False,
    )
    caplog.set_level("INFO")
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/devices/{device_id}/commands",
            headers={"X-Operator-Id": "mallory", **_CSRF_HEADERS},
            auth=_OPERATOR_AUTH,
            json={"name": "set_relay", "params": {"on": True}},
        )
        assert response.status_code == 202, response.text
        detail = client.get(
            f"/api/v1/commands/{response.json()['command_id']}",
            auth=_OPERATOR_AUTH,
        ).json()
        assert detail["issued_by"] == "operator"
    created = [
        record for record in caplog.records if getattr(record, "event", None) == "command_created"
    ]
    assert created and created[-1].actor == "operator"


def test_device_token_verified_on_ingest_and_rotation_invalidates_old_token(
    tmp_path, settings, engine, session_factory, robotfile, clock, caplog
) -> None:
    from app.fake_device import FakeDeviceClient

    token_settings = settings.model_copy(update={"require_device_token": True})
    queue = MemoryQueue(token_settings, clock)
    broker = InMemoryMqttBroker(queue, worker=None)
    publisher = BusPublisher(broker)
    worker = IngestWorker(session_factory, token_settings, publisher, clock=clock)
    broker.worker = worker
    transport = MemoryDeviceTransport(broker)
    app = create_app(
        token_settings,
        engine=engine,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    client = FakeDeviceClient(
        transport,
        robotfile,
        hardware_uid="fake-token-0001",
        state_file=tmp_path / "state.json",
        timeout_s=1.0,
    )
    caplog.set_level("INFO")
    with TestClient(app) as api:
        enroll = client.enroll()
        assert enroll["status"] == "accepted"
        device_id = uuid.UUID(client.device_id)
        old_token = client.state.device_token
        assert old_token

        # Fake-device includes its token: heartbeat/channel accepted.
        client.send_heartbeat(uptime_s=1)
        detail = api.get(f"/api/v1/devices/{device_id}").json()
        assert detail["online"] is True

        # Missing and wrong tokens are rejected and recorded as rejected.
        missing_id = uuid.uuid4()
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/heartbeat",
            heartbeat_envelope(device_id, message_id=str(missing_id)),
        )
        wrong_id = uuid.uuid4()
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/heartbeat",
            heartbeat_envelope(device_id, message_id=str(wrong_id), device_token="wrong-token-123"),
        )
        queue.drain(worker)
        with session_factory() as session:
            rows = {
                row.message_id: row
                for row in session.scalars(
                    select(Message).where(Message.message_id.in_([missing_id, wrong_id]))
                )
            }
            assert rows[missing_id].outcome == "rejected"
            assert rows[wrong_id].outcome == "rejected"
            assert "unauthorized" in (rows[missing_id].error or "")
            assert "unauthorized" in (rows[wrong_id].error or "")

        # Rotation returns a new token once and invalidates the old one.
        response = api.post(f"/api/v1/devices/{device_id}/rotate-token")
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        new_token = response.json()["device_token"]
        assert new_token and new_token != old_token
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/heartbeat",
            heartbeat_envelope(device_id, device_token=old_token),
        )
        queue.drain(worker)
        with session_factory() as session:
            rejected_count = int(
                session.scalar(
                    select(func.count())
                    .select_from(Message)
                    .where(Message.outcome == "rejected", Message.kind == "heartbeat")
                )
                or 0
            )
            assert rejected_count == 3
        client.rotate_token(new_token)
        client.send_heartbeat(uptime_s=2)
        assert old_token not in caplog.text
        assert new_token not in caplog.text


def test_per_device_ingest_rate_limit_drops_excess_messages(
    settings, session_factory, robotfile, clock, publisher, caplog
) -> None:
    rate_settings = settings.model_copy(
        update={"ingest_rate_limit_per_second": 1.0, "ingest_rate_limit_burst": 2}
    )
    queue = MemoryQueue(rate_settings, clock)
    worker = IngestWorker(session_factory, rate_settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-ratelimit-01", robotfile.canonical))
    queue.drain(worker)
    device_id = uuid.UUID(publisher.published[0][1]["device_id"])
    caplog.set_level("INFO")
    for _ in range(3):
        queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
    queue.drain(worker)
    with session_factory() as session:
        heartbeat_rows = int(
            session.scalar(
                select(func.count())
                .select_from(Message)
                .where(Message.device_id == device_id, Message.kind == "heartbeat")
            )
            or 0
        )
        assert heartbeat_rows == 2
    assert any(
        getattr(record, "event", None) == "message_rejected"
        and getattr(record, "error_code", None) == "rate_limited"
        for record in caplog.records
    )
    # After refill one more message is accepted.
    clock.advance(1.0)
    queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
    queue.drain(worker)
    with session_factory() as session:
        heartbeat_rows = int(
            session.scalar(
                select(func.count())
                .select_from(Message)
                .where(Message.device_id == device_id, Message.kind == "heartbeat")
            )
            or 0
        )
        assert heartbeat_rows == 3


def test_dlq_inspect_and_requeue_api(settings, session_factory, clock) -> None:
    store = MemoryDLQStore(
        [
            DLQSummary(
                routing_key="dm.v1.enroll",
                headers={"x-dm-dlq-reason": "poison"},
                body_size=42,
                message_id="m-1",
            ),
            DLQSummary(
                routing_key="dm.v1.x.up.heartbeat",
                headers={"x-dm-dlq-reason": "db down"},
                body_size=12,
                message_id="m-2",
            ),
        ]
    )
    app = create_app(
        settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        dlq_store=store,
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        inspected = client.get("/api/v1/ops/dlq")
        assert inspected.status_code == 200
        assert inspected.json()["depth"] == 2
        assert len(inspected.json()["messages"]) == 2
        requeued = client.post("/api/v1/ops/dlq/requeue", params={"max_messages": 1})
        assert requeued.status_code == 200
        assert requeued.json()["requeued"] == 1
        assert client.get("/api/v1/ops/dlq").json()["depth"] == 1


def test_explicit_command_retry_creates_new_command_with_audit_link(
    client, settings, session_factory, robotfile, clock, command_queue
) -> None:
    from tests.test_commands import _robotfile_with_command, _seed_online

    descriptor = _robotfile_with_command(robotfile)
    device_id, _, _, _ = _seed_online(
        session_factory, settings, descriptor, clock, hardware_uid="esp32-retry-0001"
    )
    with session_factory() as session:
        failed = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        failed.status = "failed"
        failed.completed_at = clock.current
        failed.error = "simulated failure"
        failed_id = failed.id
        session.commit()
    response = client.post(f"/api/v1/commands/{failed_id}/retry")
    assert response.status_code == 202, response.text
    new_id = response.json()["command_id"]
    assert new_id != str(failed_id)
    detail = client.get(f"/api/v1/commands/{new_id}").json()
    assert detail["retry_of_id"] == str(failed_id)
    assert detail["status"] == "pending"
    assert detail["params"] == {"on": True}
    assert len(command_queue.ready) == 1
    not_retryable = client.post(f"/api/v1/commands/{new_id}/retry")
    assert not_retryable.status_code == 409
    assert not_retryable.json()["code"] == "command_not_retryable"
    missing = client.post(f"/api/v1/commands/{uuid.uuid4()}/retry")
    assert missing.status_code == 404
    assert missing.json()["code"] == "command_not_found"


def test_dispatcher_bounded_retries_mark_command_failed(
    settings, session_factory, robotfile, clock, command_queue
) -> None:
    from tests.test_commands import _robotfile_with_command, _seed_online

    bound_settings = settings.model_copy(
        update={"command_dispatch_max_attempts": 3, "command_dispatch_backoff_s": 0.0}
    )
    descriptor = _robotfile_with_command(robotfile)
    device_id, _, _, _ = _seed_online(
        session_factory, bound_settings, descriptor, clock, hardware_uid="esp32-bound-0001"
    )
    with session_factory() as session:
        command = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="tester",
            settings=bound_settings,
            now=clock.current,
        )
        command_id = command.id

    class FailingPublisher:
        def publish(self, topic: str, payload: dict, qos: int = 1) -> None:
            raise RuntimeError("MQTT outage")

        def close(self) -> None:
            pass

    dispatcher = CommandDispatcher(session_factory, bound_settings, FailingPublisher(), clock=clock)
    command_queue.enqueue_command(command_id)
    assert command_queue.drain(dispatcher) == 3
    assert len(command_queue.nacked) == 2
    assert len(command_queue.acked) == 1
    with session_factory() as session:
        row = session.get(Command, command_id)
        assert row is not None
        assert row.status == "failed"
        assert row.error == "Command dispatch failed after retries"
        assert row.dispatch_attempts == 3


def test_production_single_user_console_has_no_login_prompt(
    settings, session_factory, clock
) -> None:
    production = settings.model_copy(
        update={
            "environment": "production",
            "api_auth_enabled": False,
            # A stale env password must not re-enable the browser login dialog.
            "api_auth_password": SecretStr("stale-operator-pass"),
        }
    )
    app = create_app(
        production,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["auth"]["enabled"] is False
        devices = client.get("/api/v1/devices")
        assert devices.status_code == 200
        assert "www-authenticate" not in devices.headers
        docs = client.get("/docs")
        assert docs.status_code == 200
        assert "www-authenticate" not in docs.headers


def test_enabled_api_auth_requires_password(tmp_path) -> None:
    enabled = Settings(
        _env_file=None,
        environment="development",
        database_url=f"sqlite:///{tmp_path / 'enabled.db'}",
        run_migrations_on_startup=False,
        api_auth_enabled=True,
        api_auth_password=SecretStr(""),
    )
    app = create_app(enabled, run_startup_migrations=False)
    with pytest.raises(RuntimeError, match="API_AUTH_PASSWORD"):
        with TestClient(app):
            pass


def test_csrf_protection_rejects_cross_site_and_missing_header(
    settings, session_factory, clock
) -> None:
    auth_settings = _auth_settings(settings)
    store = MemoryDLQStore([])
    app = create_app(
        auth_settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        dlq_store=store,
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as client:
        missing = client.post("/api/v1/ops/dlq/requeue", auth=_OPERATOR_AUTH)
        assert missing.status_code == 403
        assert missing.json()["code"] == "csrf_validation_failed"
        wrong = client.post(
            "/api/v1/ops/dlq/requeue",
            auth=_OPERATOR_AUTH,
            headers={"X-Device-Manager-CSRF": "wrong"},
        )
        assert wrong.status_code == 403
        assert wrong.json()["code"] == "csrf_validation_failed"

        cross_origin = client.post(
            "/api/v1/ops/dlq/requeue",
            auth=_OPERATOR_AUTH,
            headers={**_CSRF_HEADERS, "Origin": "https://evil.example"},
        )
        assert cross_origin.status_code == 403
        assert cross_origin.json()["code"] == "cross_origin_rejected"
        cross_site = client.post(
            "/api/v1/ops/dlq/requeue",
            auth=_OPERATOR_AUTH,
            headers={**_CSRF_HEADERS, "Sec-Fetch-Site": "cross-site"},
        )
        assert cross_site.status_code == 403
        assert cross_site.json()["code"] == "cross_origin_rejected"
        same_site = client.post(
            "/api/v1/ops/dlq/requeue",
            auth=_OPERATOR_AUTH,
            headers={**_CSRF_HEADERS, "Sec-Fetch-Site": "same-site"},
        )
        assert same_site.status_code == 403

        # Bodyless mutation also requires the header (rotate-token/retry/PATCH).
        device_id = uuid.uuid4()
        assert (
            client.post(
                f"/api/v1/devices/{device_id}/rotate-token", auth=_OPERATOR_AUTH
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/devices/{device_id}", auth=_OPERATOR_AUTH, json={"status": "disabled"}
            ).status_code
            == 403
        )

        accepted = client.post(
            "/api/v1/ops/dlq/requeue",
            auth=_OPERATOR_AUTH,
            headers={
                **_CSRF_HEADERS,
                "Origin": "http://testserver",
                "Sec-Fetch-Site": "same-origin",
            },
        )
        assert accepted.status_code == 200, accepted.text


def test_gateway_identity_mode_also_requires_csrf_header(
    settings, session_factory, clock, caplog
) -> None:
    gateway_settings = settings.model_copy(
        update={"authenticated_operator_header": "X-Authenticated-User"}
    )
    store = MemoryDLQStore(
        [DLQSummary(routing_key="dm.v1.enroll", headers={}, body_size=10, message_id="m-1")]
    )
    app = create_app(
        gateway_settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        dlq_store=store,
        clock=clock,
        run_startup_migrations=False,
    )
    caplog.set_level("INFO")
    with TestClient(app) as client:
        missing = client.post("/api/v1/ops/dlq/requeue", headers={"X-Authenticated-User": "alice"})
        assert missing.status_code == 403
        assert missing.json()["code"] == "csrf_validation_failed"
        ok = client.post(
            "/api/v1/ops/dlq/requeue",
            headers={**_CSRF_HEADERS, "X-Authenticated-User": "  alice  "},
        )
        assert ok.status_code == 200
    events = [
        record for record in caplog.records if getattr(record, "event", None) == "dlq_requeued"
    ]
    assert events and events[-1].actor == "alice"


def test_operator_mutations_log_authenticated_actor(
    settings, session_factory, robotfile, clock, caplog
) -> None:
    from tests.test_commands import _robotfile_with_command, _seed_online

    auth_settings = _auth_settings(settings)
    descriptor = _robotfile_with_command(robotfile)
    device_id, _, _, _ = _seed_online(
        session_factory, auth_settings, descriptor, clock, hardware_uid="esp32-audit-0001"
    )
    store = MemoryDLQStore(
        [DLQSummary(routing_key="dm.v1.enroll", headers={}, body_size=10, message_id="m-1")]
    )
    app = create_app(
        auth_settings,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        dlq_store=store,
        clock=clock,
        run_startup_migrations=False,
    )
    caplog.set_level("INFO")
    with TestClient(app) as client:
        patch = client.patch(
            f"/api/v1/devices/{device_id}",
            auth=_OPERATOR_AUTH,
            headers=_CSRF_HEADERS,
            json={"status": "disabled"},
        )
        assert patch.status_code == 200, patch.text
        rotate = client.post(
            f"/api/v1/devices/{device_id}/rotate-token",
            auth=_OPERATOR_AUTH,
            headers=_CSRF_HEADERS,
        )
        assert rotate.status_code == 200, rotate.text
        requeue = client.post("/api/v1/ops/dlq/requeue", auth=_OPERATOR_AUTH, headers=_CSRF_HEADERS)
        assert requeue.status_code == 200, requeue.text
    events = {
        getattr(record, "event", None): getattr(record, "actor", None)
        for record in caplog.records
        if getattr(record, "event", None)
        in {"device_disabled", "device_token_rotated", "dlq_requeued"}
    }
    assert events == {
        "device_disabled": "operator",
        "device_token_rotated": "operator",
        "dlq_requeued": "operator",
    }


def test_invalid_device_tokens_do_not_consume_victim_rate_limit_bucket(
    settings, session_factory, robotfile, clock, publisher, caplog
) -> None:
    token_settings = settings.model_copy(
        update={
            "require_device_token": True,
            "ingest_rate_limit_per_second": 0.001,
            "ingest_rate_limit_burst": 2,
        }
    )
    queue = MemoryQueue(token_settings, clock)
    worker = IngestWorker(session_factory, token_settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-token-rate-01", robotfile.canonical))
    queue.drain(worker)
    device_id = uuid.UUID(publisher.published[0][1]["device_id"])
    token = publisher.published[0][1]["device_token"]
    caplog.set_level("INFO")

    # One valid heartbeat consumes 1 of 2 burst tokens.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/heartbeat",
        heartbeat_envelope(device_id, device_token=token),
    )
    queue.drain(worker)
    # Invalid token attempts are rejected but must not drain the victim bucket.
    for _ in range(5):
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/heartbeat",
            heartbeat_envelope(device_id, device_token="wrong-token-000"),
        )
        queue.drain(worker)
    # Second valid message still has the remaining token; a third is rate-limited.
    for _ in range(2):
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/heartbeat",
            heartbeat_envelope(device_id, device_token=token),
        )
        queue.drain(worker)

    with session_factory() as session:
        ok_rows = int(
            session.scalar(
                select(func.count())
                .select_from(Message)
                .where(
                    Message.device_id == device_id,
                    Message.kind == "heartbeat",
                    Message.outcome == "ok",
                )
            )
            or 0
        )
        rejected_rows = int(
            session.scalar(
                select(func.count())
                .select_from(Message)
                .where(
                    Message.device_id == device_id,
                    Message.kind == "heartbeat",
                    Message.outcome == "rejected",
                )
            )
            or 0
        )
    assert ok_rows == 2
    assert rejected_rows == 5
    rate_limited = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "message_rejected"
        and getattr(record, "error_code", None) == "rate_limited"
    ]
    assert len(rate_limited) == 1
    assert rate_limited[0].device_id == str(device_id)


def test_enrollment_rate_limit_and_bounded_bucket_memory(
    settings, session_factory, robotfile, clock, publisher, caplog
) -> None:
    from app.messaging.worker import IngestRateLimiter
    from app.persistence.models import Device

    enroll_settings = settings.model_copy(
        update={
            "enroll_rate_limit_per_second": 0.001,
            "enroll_rate_limit_burst": 1,
            "enroll_global_rate_limit_per_second": 0.001,
            "enroll_global_rate_limit_burst": 1,
        }
    )
    queue = MemoryQueue(enroll_settings, clock)
    worker = IngestWorker(session_factory, enroll_settings, publisher, clock=clock)
    caplog.set_level("INFO")
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-enroll-rl-01", robotfile.canonical))
    queue.drain(worker)
    # Same hardware_uid is dropped by its per-uid bucket before DB processing.
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-enroll-rl-01", robotfile.canonical))
    queue.drain(worker)
    # A different hardware_uid is dropped by the global enrollment bucket.
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-enroll-rl-02", robotfile.canonical))
    queue.drain(worker)
    with session_factory() as session:
        count = int(
            session.scalar(
                select(func.count())
                .select_from(Device)
                .where(Device.hardware_uid.like("esp32-enroll-rl-%"))
            )
            or 0
        )
    assert count == 1
    events = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "message_rejected"
        and getattr(record, "error_code", None) == "rate_limited"
        and str(getattr(record, "hardware_uid", "")).startswith("esp32-enroll-rl-")
    ]
    assert {event.hardware_uid for event in events} == {"esp32-enroll-rl-01", "esp32-enroll-rl-02"}

    limiter = IngestRateLimiter(rate_per_second=10.0, burst=2, max_buckets=3)
    for index in range(10):
        assert limiter.allow(f"device-{index}", clock.current) is True
    assert len(limiter._buckets) == 3
