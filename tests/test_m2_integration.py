from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.commands.dispatcher import CommandDispatcher, command_topic
from app.commands.service import command_timeout_sweep
from app.fake_device import FakeDeviceClient
from app.main import create_app
from app.messaging.worker import IngestWorker
from app.persistence.models import Command, Message
from app.state.service import offline_sweep
from tests.support import (
    BusPublisher,
    InMemoryMqttBroker,
    MemoryCommandPublisher,
    MemoryCommandQueue,
    MemoryDeviceTransport,
    MemoryQueue,
)


def _build_m2_stack(settings, engine, session_factory, clock) -> dict:
    queue = MemoryQueue(settings, clock)
    command_queue = MemoryCommandQueue(settings, clock)
    broker = InMemoryMqttBroker(queue, worker=None)
    publisher = BusPublisher(broker)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    broker.worker = worker
    dispatcher = CommandDispatcher(session_factory, settings, publisher, clock=clock)
    command_publisher = MemoryCommandPublisher(command_queue)
    transport = MemoryDeviceTransport(broker)
    app = create_app(
        settings,
        engine=engine,
        session_factory=session_factory,
        queue_health_check=lambda: (True, "ok"),
        command_publisher=command_publisher,
        clock=clock,
        run_startup_migrations=False,
    )
    return {
        "queue": queue,
        "command_queue": command_queue,
        "command_publisher": command_publisher,
        "dispatcher": dispatcher,
        "broker": broker,
        "publisher": publisher,
        "worker": worker,
        "transport": transport,
        "app": app,
    }


def _post_command(api, device_id, name, params):
    return api.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": name, "params": params},
    )


def _dispatch(stack):
    assert stack["command_queue"].drain(stack["dispatcher"]) >= 0


def test_m2_fake_device_channels_commands_and_failure_paths_e2e(
    tmp_path, settings, engine, session_factory, robotfile, clock
) -> None:
    stack = _build_m2_stack(settings, engine, session_factory, clock)
    device = FakeDeviceClient(
        stack["transport"],
        robotfile,
        hardware_uid="fake-m2-e2e-001",
        state_file=tmp_path / "m2-state.json",
        name="Fake M2 device",
        timeout_s=1.0,
    )
    with TestClient(stack["app"], headers={"X-Device-Manager-CSRF": "1"}) as api:
        assert device.enroll()["status"] == "accepted"
        device.send_heartbeat(uptime_s=1)
        assert api.get(f"/api/v1/devices/{device.device_id}").json()["online"] is True

        # Channel data: simulated valid, duplicate, invalid and undeclared.
        envelopes = device.send_simulated_channels(seed=3)
        assert {envelope["channel"] for envelope in envelopes} == {"telemetry", "events"}
        api_messages = api.get(
            f"/api/v1/devices/{device.device_id}/messages",
            params={"kind": "channel_data"},
        ).json()
        assert api_messages["total"] == 2
        assert all(row["outcome"] == "ok" for row in api_messages["items"])

        duplicate_result = device.run_duplicate_channel(channel="telemetry", seed=1)
        assert duplicate_result["sent"] == 2
        messages = api.get(
            f"/api/v1/devices/{device.device_id}/messages",
            params={"kind": "channel_data", "channel": "telemetry"},
        ).json()["items"]
        matching = [row for row in messages if row["message_id"] == duplicate_result["message_id"]]
        assert len(matching) == 1

        device.send_channel_data("telemetry", {"temperature": 999, "relay_on": True})
        device.send_channel_data("events", {"severity": "critical", "code": "x"})
        device.send_channel_data("undeclared", {"x": 1})
        rejected = api.get(
            f"/api/v1/devices/{device.device_id}/messages",
            params={"kind": "channel_data", "outcome": "rejected"},
        ).json()
        assert rejected["total"] == 3
        rejected_codes = {row["error"] for row in rejected["items"]}
        assert any("out_of_range" in error for error in rejected_codes)
        assert any("invalid_enum" in error for error in rejected_codes)
        assert any("undeclared_channel" in error for error in rejected_codes)

        # Lossy scenario is deterministic and stores each sent message once.
        first = device.run_lossy_channels(count=6, seed=7, delay_s=0)
        second = device.run_lossy_channels(count=6, seed=7, delay_s=0)
        assert first == second
        assert first["sent"] + first["dropped"] == 6

        # Command success end to end through dm.commands -> downlink -> ack/result.
        response = _post_command(api, device.device_id, "set_relay", {"on": True})
        assert response.status_code == 202, response.text
        success_id = response.json()["command_id"]
        _dispatch(stack)
        assert api.get(f"/api/v1/commands/{success_id}").json()["status"] == "sent"
        handled = device.handle_pending_commands()
        assert len(handled) == 1
        assert handled[0]["status"] == "succeeded"
        detail = api.get(f"/api/v1/commands/{success_id}").json()
        assert detail["status"] == "succeeded"
        assert detail["result"] == {"ok": True}
        assert detail["sent_at"] and detail["acked_at"] and detail["completed_at"]
        assert detail["error"] is None

        # Failed result.
        response = _post_command(api, device.device_id, "read_sensor", {})
        assert response.status_code == 202
        failed_id = response.json()["command_id"]
        _dispatch(stack)
        handled = device.handle_pending_commands(behavior="fail")
        assert handled[0]["status"] == "failed"
        detail = api.get(f"/api/v1/commands/{failed_id}").json()
        assert detail["status"] == "failed"
        assert "simulated command failure" in detail["error"]

        # Device-level rejection ack.
        response = _post_command(api, device.device_id, "set_relay", {"on": False})
        assert response.status_code == 202
        rejected_id = response.json()["command_id"]
        _dispatch(stack)
        handled = device.handle_pending_commands(behavior="reject")
        assert handled[0]["status"] == "rejected"
        detail = api.get(f"/api/v1/commands/{rejected_id}").json()
        assert detail["status"] == "failed"
        assert "simulated rejection" in detail["error"]

        # Timeout and late result: terminal timeout preserved, late result flagged.
        response = _post_command(api, device.device_id, "set_relay", {"on": True})
        assert response.status_code == 202
        timeout_id = response.json()["command_id"]
        _dispatch(stack)
        handled = device.handle_pending_commands(behavior="silence")
        assert handled[0]["status"] == "silent"
        assert api.get(f"/api/v1/commands/{timeout_id}").json()["status"] == "sent"
        clock.advance(11)
        with session_factory() as session:
            timed_out = command_timeout_sweep(session, settings, now=clock.current)
        assert uuid.UUID(timeout_id) in timed_out.timed_out
        assert api.get(f"/api/v1/commands/{timeout_id}").json()["status"] == "timeout"
        device.send_command_result(timeout_id, "succeeded", result={"late": True})
        detail = api.get(f"/api/v1/commands/{timeout_id}").json()
        assert detail["status"] == "timeout"
        assert detail["result"] is None
        assert detail["late_result"]["status"] == "succeeded"
        assert detail["late_result"]["result"] == {"late": True}
        assert detail["late_result_at"] is not None

        # Offline device refuses commands; a new heartbeat restores service.
        clock.advance(61)
        with session_factory() as session:
            assert offline_sweep(session, settings, now=clock.current)
        assert api.get(f"/api/v1/devices/{device.device_id}").json()["online"] is False
        response = _post_command(api, device.device_id, "set_relay", {"on": True})
        assert response.status_code == 409
        assert response.json()["code"] == "device_offline"
        device.send_heartbeat(uptime_s=2)
        assert api.get(f"/api/v1/devices/{device.device_id}").json()["online"] is True

        # Disable/enable guard on commands and ingest.
        patch = api.patch(f"/api/v1/devices/{device.device_id}", json={"status": "disabled"})
        assert patch.status_code == 200
        assert patch.json()["online"] is False
        response = _post_command(api, device.device_id, "set_relay", {"on": True})
        assert response.status_code == 409
        assert response.json()["code"] == "device_disabled"
        device.send_channel_data("telemetry", {"temperature": 22.0, "relay_on": True})
        rejected_disabled = api.get(
            f"/api/v1/devices/{device.device_id}/messages",
            params={"outcome": "rejected", "channel": "telemetry"},
        ).json()
        assert any(
            row["error"] and "device_disabled" in row["error"] for row in rejected_disabled["items"]
        )
        patch = api.patch(f"/api/v1/devices/{device.device_id}", json={"status": "active"})
        assert patch.json()["online"] is False
        assert _post_command(api, device.device_id, "set_relay", {"on": True}).status_code == 409


def test_duplicate_command_delivery_executes_once_on_fake_device(
    tmp_path, settings, engine, session_factory, robotfile, clock
) -> None:
    stack = _build_m2_stack(settings, engine, session_factory, clock)
    device = FakeDeviceClient(
        stack["transport"],
        robotfile,
        hardware_uid="fake-m2-dup-0001",
        state_file=tmp_path / "dup-state.json",
        timeout_s=1.0,
    )
    with TestClient(stack["app"], headers={"X-Device-Manager-CSRF": "1"}) as api:
        assert device.enroll()["status"] == "accepted"
        device.send_heartbeat(uptime_s=1)
        response = _post_command(api, device.device_id, "set_relay", {"on": True})
        assert response.status_code == 202
        command_id = response.json()["command_id"]
        _dispatch(stack)
        command = api.get(f"/api/v1/commands/{command_id}").json()
        # Re-publish the same downlink command to simulate at-least-once delivery.
        payload = {
            "spec_version": "1",
            "command_id": command_id,
            "device_id": device.device_id,
            "name": "set_relay",
            "params": {"on": True},
            "issued_at": command["issued_at"],
            "expires_at": command["expires_at"],
        }
        stack["broker"].publish_server(command_topic(device.device_id), payload, qos=1)
        # Add a second copy before the device processes either.
        stack["broker"].publish_server(command_topic(device.device_id), payload, qos=1)
        handled = device.handle_pending_commands()
        assert len(handled) == 3
        assert handled[0]["status"] == "succeeded"
        assert handled[1]["status"] == "duplicate"
        assert handled[2]["status"] == "duplicate"
        assert handled[1]["executed"] is False
        assert handled[2]["executed"] is False
        with session_factory() as session:
            results = session.scalars(
                select(Message).where(
                    Message.device_id == uuid.UUID(device.device_id),
                    Message.kind == "command_result",
                )
            ).all()
            assert len(results) == 1
            acks = session.scalars(
                select(Message).where(
                    Message.device_id == uuid.UUID(device.device_id),
                    Message.kind == "command_ack",
                )
            ).all()
            assert len(acks) == 1
            command_row = session.get(Command, uuid.UUID(command_id))
            assert command_row.status == "succeeded"
            assert command_row.attempts == 1


def test_m2_channel_ingest_commands_history_api_and_openapi(
    tmp_path, settings, engine, session_factory, robotfile, clock
) -> None:
    stack = _build_m2_stack(settings, engine, session_factory, clock)
    device = FakeDeviceClient(
        stack["transport"],
        robotfile,
        hardware_uid="fake-m2-api-00001",
        state_file=tmp_path / "api-state.json",
        timeout_s=1.0,
    )
    with TestClient(stack["app"], headers={"X-Device-Manager-CSRF": "1"}) as api:
        assert device.enroll()["status"] == "accepted"
        device.send_heartbeat(uptime_s=1)
        device.send_simulated_channels(seed=2)
        for index in range(3):
            clock.advance(1)
            response = _post_command(api, device.device_id, "set_relay", {"on": bool(index % 2)})
            assert response.status_code == 202
        assert len(api.get(f"/api/v1/devices/{device.device_id}/commands").json()["items"]) == 3
        _dispatch(stack)
        device.handle_pending_commands(max_messages=10)
        history = api.get(f"/api/v1/devices/{device.device_id}/commands").json()
        assert history["total"] == 3
        assert all(row["status"] == "succeeded" for row in history["items"])
        detail = api.get(f"/api/v1/devices/{device.device_id}").json()
        assert detail["last_command"]["id"] == history["items"][0]["id"]
        assert detail["last_command"]["status"] == "succeeded"
        # Channel and command messages are queryable through the messages API.
        messages = api.get(
            f"/api/v1/devices/{device.device_id}/messages",
            params={"kind": "command_result"},
        ).json()
        assert messages["total"] == 3
        paths = api.get("/openapi.json").json()["paths"]
        assert "/api/v1/devices/{device_id}/commands" in paths
        assert "/api/v1/commands/{command_id}" in paths
        assert "patch" in paths["/api/v1/devices/{device_id}"]
        with session_factory() as session:
            total_messages = int(session.scalar(select(func.count()).select_from(Message)) or 0)
            assert total_messages >= 9
