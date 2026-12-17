from __future__ import annotations

import json
import logging
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import Settings
from app.logging import JsonFormatter
from app.main import create_app
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, DeviceCredential, Message, RobotFileVersion
from tests.support import (
    BusPublisher,
    InMemoryMqttBroker,
    MemoryDeviceTransport,
    MemoryQueue,
    RecordingPublisher,
)


def test_settings_repr_and_dump_never_expose_secrets() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://user:DB_CANARY@magicbox.local:5432/db",
        queue_username="queue-user",
        queue_password="QUEUE_CANARY",
        mqtt_username="mqtt-user",
        mqtt_password="MQTT_CANARY",
    )
    rendered = "\n".join(
        [
            repr(settings),
            str(settings.model_dump()),
            settings.model_dump_json(),
        ]
    )
    assert "DB_CANARY" not in rendered
    assert "QUEUE_CANARY" not in rendered
    assert "MQTT_CANARY" not in rendered
    assert settings.database_dsn.endswith("/db")


def test_log_formatter_redacts_sensitive_keys_and_dsn_credentials() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        "test", logging.INFO, __file__, 1, "connected to postgresql://u:DSN_CANARY@h/db", (), None
    )
    record.device_token = "TOKEN_CANARY"
    record.password = "PASS_CANARY"
    rendered = formatter.format(record)
    assert "TOKEN_CANARY" not in rendered
    assert "PASS_CANARY" not in rendered
    assert "DSN_CANARY" not in rendered
    assert "********" in rendered
    assert "u:***@" in rendered


def _stack(settings, engine, session_factory, clock):
    queue = MemoryQueue(settings, clock)
    broker = InMemoryMqttBroker(queue, worker=None)
    publisher = BusPublisher(broker)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    broker.worker = worker
    transport = MemoryDeviceTransport(broker)
    app = create_app(
        settings,
        engine=engine,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        clock=clock,
        run_startup_migrations=False,
    )
    return queue, broker, worker, transport, app


def test_plaintext_token_only_in_accepted_ack_never_logs_db_or_api(
    tmp_path, engine, session_factory, settings, robotfile, clock, caplog
) -> None:
    from app.fake_device import FakeDeviceClient

    queue, broker, worker, transport, app = _stack(settings, engine, session_factory, clock)
    client = FakeDeviceClient(
        transport,
        robotfile,
        hardware_uid="fake-canary-0001",
        state_file=tmp_path / "canary-state.json",
        timeout_s=1.0,
    )
    caplog.set_level("INFO")
    fixed_message_id = str(uuid.uuid4())
    with TestClient(app) as api:
        reply = client.enroll(message_id=fixed_message_id)
        assert reply["status"] == "accepted"
        token = reply["device_token"]
        assert token in client.state.device_token
        assert token not in caplog.text
        assert token not in api.get("/api/v1/devices").text
        assert token not in api.get(f"/api/v1/devices/{client.device_id}").text
        assert token not in api.get(f"/api/v1/devices/{client.device_id}/messages").text

        # The accepted ack is the only queued/published payload carrying the token.
        token_payloads = [
            payload
            for _topic, payload, _qos in broker.published_by_server
            if token in json.dumps(payload)
        ]
        assert len(token_payloads) == 1
        assert token_payloads[0]["type"] == "enroll_ack"
        assert token_payloads[0]["status"] == "accepted"
        assert queue.dlq == []
        assert queue.retry_scheduled == []

        duplicate = client.enroll(message_id=fixed_message_id)
        assert duplicate["status"] == "rejected"
        assert duplicate["error"]["code"] == "already_enrolled"
        assert "device_token" not in duplicate
        assert token not in caplog.text

    with session_factory() as session:
        credential = session.get(DeviceCredential, uuid.UUID(client.device_id))
        assert credential is not None
        assert credential.token_hash != token
        assert token not in credential.token_hash
        for row in session.scalars(select(Message)).all():
            assert token not in json.dumps(row.payload)
            assert token not in (row.error or "")
        for row in session.scalars(select(RobotFileVersion)).all():
            assert token not in row.raw_yaml
            assert token not in json.dumps(row.parsed)


def test_reply_or_downlink_messages_in_ingest_are_rejected_without_leaking(
    settings, session_factory, clock, caplog
) -> None:
    queue = MemoryQueue(settings, clock)
    publisher = RecordingPublisher()
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    token = "SECRET_ENROLL_TOKEN_CANARY_123"
    device_id = uuid.uuid4()
    reply_body = json.dumps(
        {
            "spec_version": "1",
            "message_id": str(uuid.uuid4()),
            "type": "enroll_ack",
            "status": "accepted",
            "device_id": str(device_id),
            "device_token": token,
            "heartbeat_interval_s": 30,
        }
    )
    downlink_body = json.dumps(
        {
            "spec_version": "1",
            "command_id": str(uuid.uuid4()),
            "device_id": str(device_id),
            "name": "set_relay",
            "params": {"on": True},
        }
    )
    caplog.set_level("DEBUG")
    queue.enqueue_raw(reply_body, "dm.v1.enroll.fake-canary-0001.reply")
    queue.enqueue_raw(downlink_body, f"dm.v1.{device_id}.down.command")
    queue.drain(worker)

    assert len(queue.acked) == 2
    assert queue.dlq == []
    assert queue.retry_scheduled == []
    assert publisher.published == []
    assert token not in caplog.text
    assert "SECRET_ENROLL_TOKEN" not in caplog.text
    with session_factory() as session:
        assert int(session.scalar(select(func.count()).select_from(Message)) or 0) == 0
        assert int(session.scalar(select(func.count()).select_from(Device)) or 0) == 0


def test_health_error_details_are_sanitized(session_factory, settings, clock) -> None:
    def broken_queue_check():
        return False, "unavailable"

    app = create_app(
        settings,
        session_factory=session_factory,
        queue_health_check=broken_queue_check,
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as api:
        response = api.get("/health")
        assert response.status_code == 503
        assert response.json()["checks"]["queue"]["detail"] == "unavailable"
        assert "password" not in response.text.lower()
        assert "traceback" not in response.text.lower()

    # Default RabbitMQ health check fails closed without credentials and stays sanitized.
    app = create_app(
        settings,
        session_factory=session_factory,
        queue_health_check=None,
        clock=clock,
        run_startup_migrations=False,
    )
    with TestClient(app) as api:
        response = api.get("/health")
        assert response.status_code == 503
        text = response.text.lower()
        assert "credentials" not in text
        assert "guest" not in text
        assert "traceback" not in text


def test_security_headers_and_write_body_limit(client, settings) -> None:
    for path in ("/health", "/api/v1/devices", "/not-a-route"):
        response = client.get(path)
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert "default-src 'self'" in response.headers["content-security-policy"]
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert docs.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in docs.headers

    oversized = "x" * (settings.max_request_body_bytes + 1)
    device_id = uuid.uuid4()
    for method, path, body in (
        (
            "post",
            f"/api/v1/devices/{device_id}/commands",
            {"name": "set_relay", "params": {"on": True}, "pad": oversized},
        ),
        (
            "patch",
            f"/api/v1/devices/{device_id}",
            {"status": "disabled", "pad": oversized},
        ),
    ):
        response = getattr(client, method)(path, json=body)
        assert response.status_code == 413, response.text
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == "payload_too_large"
        assert response.headers["x-content-type-options"] == "nosniff"


def test_chunked_write_body_without_content_length_is_limited(client, settings) -> None:
    oversized = "x" * (settings.max_request_body_bytes + 1)

    def chunks():
        yield b'{"status":"disabled","pad":"'
        yield oversized.encode()
        yield b'"}'

    response = client.patch(
        f"/api/v1/devices/{uuid.uuid4()}",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "payload_too_large"
    assert response.headers["x-content-type-options"] == "nosniff"

    # A small chunked body is still replayed to the app normally (404 device).
    def small_chunks():
        yield b'{"status":"disabled"}'

    small = client.patch(
        f"/api/v1/devices/{uuid.uuid4()}",
        content=small_chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert small.status_code == 404, small.text
    assert small.json()["code"] == "device_not_found"
