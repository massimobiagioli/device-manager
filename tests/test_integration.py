from __future__ import annotations

import copy
import os
import stat
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.descriptor import validate_document
from app.fake_device import FakeDeviceClient
from app.main import create_app
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, Message
from app.state.service import offline_sweep
from tests.support import (
    BusPublisher,
    InMemoryMqttBroker,
    MemoryDeviceTransport,
    MemoryQueue,
)


def _build_stack(settings, engine, session_factory, clock) -> dict:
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
    return {
        "queue": queue,
        "broker": broker,
        "publisher": publisher,
        "worker": worker,
        "transport": transport,
        "app": app,
    }


def test_fake_device_enroll_heartbeat_offline_api_e2e(
    tmp_path, settings, engine, session_factory, robotfile, clock, caplog
) -> None:
    stack = _build_stack(settings, engine, session_factory, clock)
    state_file = tmp_path / "fake-device-state.json"
    client = FakeDeviceClient(
        stack["transport"],
        robotfile,
        hardware_uid="fake-integration-001",
        state_file=state_file,
        name="Fake greenhouse thermostat",
        timeout_s=1.0,
    )
    with TestClient(stack["app"]) as api:
        caplog.set_level("INFO")
        enroll_reply = client.enroll()
        assert enroll_reply["status"] == "accepted"
        assert enroll_reply["device_id"] == client.device_id
        assert enroll_reply["device_token"] == client.state.device_token
        assert enroll_reply["heartbeat_interval_s"] == 30
        assert state_file.exists()
        assert stat.S_IMODE(os.stat(state_file).st_mode) == 0o600
        # Logs never contain the plaintext token.
        assert client.state.device_token not in caplog.text

        devices = api.get("/api/v1/devices").json()
        assert devices["total"] == 1
        item = devices["items"][0]
        assert item["hardware_uid"] == "fake-integration-001"
        assert item["name"] == "Fake greenhouse thermostat"
        assert item["online"] is False
        assert item["descriptor_version"] == 1
        assert client.state.device_token not in api.get("/api/v1/devices").text

        detail = api.get(f"/api/v1/devices/{client.device_id}").json()
        assert detail["active_descriptor"]["parsed"]["name"] == "greenhouse-thermostat"
        assert detail["last_seen_at"] is None

        client.send_heartbeat(uptime_s=5)
        detail = api.get(f"/api/v1/devices/{client.device_id}").json()
        assert detail["online"] is True
        assert detail["last_seen_at"] is not None
        assert detail["last_heartbeat_at"] is not None
        messages = api.get(f"/api/v1/devices/{client.device_id}/messages").json()
        assert messages["total"] == 2
        assert [row["kind"] for row in messages["items"]] == ["heartbeat", "enroll"]

        # Advance past max(2 * 30, 60) = 60s; the sweep marks offline and API sees it.
        clock.advance(61)
        assert api.get(f"/api/v1/devices/{client.device_id}").json()["online"] is False
        with session_factory() as session:
            transitions = offline_sweep(session, settings, now=clock.current)
        assert transitions == [uuid.UUID(client.device_id)]
        assert any(getattr(record, "event", None) == "device_offline" for record in caplog.records)
        assert api.get(f"/api/v1/devices/{client.device_id}").json()["online"] is False

        # A new heartbeat brings the device back online.
        clock.advance(1)
        client.send_heartbeat(uptime_s=62)
        detail = api.get(f"/api/v1/devices/{client.device_id}").json()
        assert detail["online"] is True
        assert any(getattr(record, "event", None) == "device_online" for record in caplog.records)


def test_fake_device_re_registration_versions_and_idempotency(
    tmp_path, settings, engine, session_factory, robotfile, clock
) -> None:
    stack = _build_stack(settings, engine, session_factory, clock)
    client = FakeDeviceClient(
        stack["transport"],
        robotfile,
        hardware_uid="fake-register-001",
        state_file=tmp_path / "state.json",
        timeout_s=1.0,
    )
    with TestClient(stack["app"]) as api:
        assert client.enroll()["status"] == "accepted"
        updated_doc = copy.deepcopy(robotfile.canonical)
        updated_doc["firmware_version"] = "1.2.0"
        updated_doc["heartbeat_interval_s"] = 45
        updated = validate_document(updated_doc)
        reply = client.re_register(updated)
        assert reply["status"] == "accepted"
        assert reply["descriptor_id"] is not None

        detail = api.get(f"/api/v1/devices/{client.device_id}").json()
        assert detail["firmware_version"] == "1.2.0"
        assert detail["descriptor_version"] == 2
        assert detail["active_descriptor"]["id"] == reply["descriptor_id"]

        descriptors = api.get(f"/api/v1/devices/{client.device_id}/descriptors").json()
        assert descriptors["total"] == 2
        assert [row["version"] for row in descriptors["items"]] == [2, 1]

        # Re-registering the same content hash is idempotent.
        same = client.re_register(updated)
        assert same["status"] == "accepted"
        assert same["descriptor_id"] == reply["descriptor_id"]
        assert api.get(f"/api/v1/devices/{client.device_id}/descriptors").json()["total"] == 2


def test_duplicate_enrollment_and_invalid_robotfile_e2e(
    tmp_path, settings, engine, session_factory, robotfile, clock
) -> None:
    stack = _build_stack(settings, engine, session_factory, clock)
    with TestClient(stack["app"]) as api:
        fixed_message_id = str(uuid.uuid4())
        client = FakeDeviceClient(
            stack["transport"],
            robotfile,
            hardware_uid="fake-duplicate-01",
            state_file=tmp_path / "dup-state.json",
            timeout_s=1.0,
        )
        first = client.enroll(message_id=fixed_message_id)
        assert first["status"] == "accepted"
        token = client.state.device_token
        assert token == first["device_token"]

        duplicate = client.enroll(message_id=fixed_message_id)
        assert duplicate["status"] == "rejected"
        assert duplicate["error"]["code"] == "already_enrolled"
        assert "device_token" not in duplicate
        assert client.state.device_token == token

        devices = api.get("/api/v1/devices", params={"hardware": "esp32"}).json()
        assert devices["total"] == 1
        detail = api.get(f"/api/v1/devices/{client.device_id}").json()
        assert detail["hardware_uid"] == "fake-duplicate-01"
        messages = api.get(f"/api/v1/devices/{client.device_id}/messages").json()
        assert messages["total"] == 1
        with session_factory() as session:
            assert session.scalar(select(func.count()).select_from(Message)) == 1

        # Invalid RobotFile is rejected without creating a device.
        broken_yaml = """robotfile: "1"
name: broken-fake
hardware: unknown-board
firmware_version: "1.0.0"
heartbeat_interval_s: 30
channels:
  - name: telemetry
    direction: uplink
    qos: 0
    fields:
      - key: value
        type: integer
commands: []
"""
        invalid_client = FakeDeviceClient(
            stack["transport"],
            robotfile,
            hardware_uid="fake-invalid-0001",
            state_file=tmp_path / "invalid-state.json",
            timeout_s=1.0,
        )
        rejected = invalid_client.enroll_raw(broken_yaml)
        assert rejected["status"] == "rejected"
        assert rejected["error"]["code"] == "invalid_robotfile"
        assert rejected["error"]["path"] == "hardware"
        assert "device_token" not in rejected

        devices_after = api.get("/api/v1/devices").json()
        assert devices_after["total"] == 1
        assert all(item["hardware_uid"] != "fake-invalid-0001" for item in devices_after["items"])
        with session_factory() as session:
            assert session.scalar(select(func.count()).select_from(Device)) == 1
            rejected_rows = session.scalars(
                select(Message).where(Message.outcome == "rejected")
            ).all()
            assert len(rejected_rows) == 1
            assert rejected_rows[0].device_id is None
            assert "invalid_robotfile" in (rejected_rows[0].error or "")
