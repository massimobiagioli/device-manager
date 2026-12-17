from __future__ import annotations

import uuid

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
            "api_auth_username": "operator",
            "api_auth_password": SecretStr("test-operator-pass"),
        }
    )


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
        good = client.get("/api/v1/devices", auth=("operator", "test-operator-pass"))
        assert good.status_code == 200
        docs = client.get("/docs", auth=("operator", "test-operator-pass"))
        assert docs.status_code == 200


def test_issued_by_uses_authenticated_basic_principal(
    settings, session_factory, robotfile, clock, command_queue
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
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/devices/{device_id}/commands",
            headers={"X-Operator-Id": "mallory"},
            auth=("operator", "test-operator-pass"),
            json={"name": "set_relay", "params": {"on": True}},
        )
        assert response.status_code == 202, response.text
        detail = client.get(
            f"/api/v1/commands/{response.json()['command_id']}",
            auth=("operator", "test-operator-pass"),
        ).json()
        assert detail["issued_by"] == "operator"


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


def test_production_requires_api_auth_password(tmp_path) -> None:
    import pytest

    production = Settings(
        _env_file=None,
        environment="production",
        database_url=f"sqlite:///{tmp_path / 'prod.db'}",
        run_migrations_on_startup=False,
        api_auth_password=SecretStr(""),
    )
    app = create_app(production, run_startup_migrations=False)
    with pytest.raises(RuntimeError, match="API_AUTH_PASSWORD"):
        with TestClient(app):
            pass
