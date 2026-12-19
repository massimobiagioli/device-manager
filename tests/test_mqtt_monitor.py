from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from app.commands.dispatcher import CommandDispatcher, dispatch_command
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, MqttEvent
from tests.support import (
    MemoryQueue,
    RecordingPublisher,
    enroll_envelope,
    heartbeat_envelope,
)


def _seed_enroll(session_factory, settings, robotfile, clock, *, hardware_uid="mqtt-mon-0001"):
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope(hardware_uid, robotfile.canonical))
    queue.drain(worker)
    reply = publisher.published[-1][1]
    return uuid.UUID(reply["device_id"]), reply.get("device_token"), worker, queue, publisher


def _channel_envelope(device_id, payload, *, channel="telemetry", message_id=None):
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "channel_data",
        "device_id": str(device_id),
        "channel": channel,
        "sent_at": "2026-12-17T12:00:00Z",
        "payload": payload,
    }


def _ack_envelope(device_id, command_id, status="accepted", message_id=None):
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "command_ack",
        "device_id": str(device_id),
        "sent_at": "2026-12-17T12:00:00Z",
        "payload": {"command_id": str(command_id), "status": status},
    }


def test_mqtt_monitor_history_directions_pagination_and_redaction(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_id, token, worker, queue, _publisher = _seed_enroll(
        session_factory, settings, robotfile, clock
    )
    assert token is not None

    response = client.get(f"/api/v1/devices/{device_id}/mqtt-monitor")
    assert response.status_code == 200
    body = response.json()
    assert body["has_more"] is False
    assert [item["direction"] for item in body["items"]] == ["in", "out"]
    assert body["items"][0]["kind"] == "enroll"
    assert body["items"][0]["outcome"] == "ok"
    assert body["items"][0]["payload"]["robotfile"] == "…[RobotFile omesso]"
    assert body["items"][1]["kind"] == "enroll_ack"
    assert body["items"][1]["outcome"] == "sent"
    assert body["items"][1]["payload"]["device_token"] == "********"
    assert token not in response.text
    assert all(isinstance(item["id"], str) for item in body["items"])

    # Accepted inbound heartbeat.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/heartbeat",
        heartbeat_envelope(device_id),
    )
    queue.drain(worker)

    # Accepted channel data uses the validated payload.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/channel/telemetry",
        _channel_envelope(device_id, {"temperature": 24.5, "relay_on": False}),
    )
    queue.drain(worker)

    # Rejected channel data must still be logged with secrets redacted.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/channel/telemetry",
        _channel_envelope(
            device_id,
            {
                "temperature": "bad",
                "relay_on": True,
                "password": "super-secret-password",
                "nested": {"access_token": "tok-123456789", "ok": 1},
            },
        ),
    )
    queue.drain(worker)

    # Outbound command via dispatcher.
    created = client.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": "set_relay", "params": {"on": True}},
    )
    assert created.status_code == 202, created.text
    command_id = created.json()["command_id"]
    dispatcher = CommandDispatcher(session_factory, settings, RecordingPublisher(), clock=clock)
    queue_command = client.app.state.command_publisher.queue
    queue_command.drain(dispatcher)
    assert len(queue_command.ready) == 0

    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-ack",
        _ack_envelope(device_id, command_id, "accepted"),
    )
    queue.drain(worker)

    response = client.get(f"/api/v1/devices/{device_id}/mqtt-monitor")
    assert response.status_code == 200
    body = response.json()
    items = body["items"]
    assert [item["direction"] for item in items] == [
        "in",
        "out",
        "in",
        "in",
        "in",
        "out",
        "in",
    ]
    assert [item["kind"] for item in items] == [
        "enroll",
        "enroll_ack",
        "heartbeat",
        "channel_data",
        "channel_data",
        "command",
        "command_ack",
    ]
    assert items[3]["outcome"] == "ok"
    assert items[3]["payload"] == {"temperature": 24.5, "relay_on": False}
    assert items[4]["outcome"] == "rejected"
    assert items[4]["error"] and "unknown_field" in items[4]["error"]
    assert items[4]["payload"]["password"] == "********"
    assert items[4]["payload"]["nested"]["access_token"] == "********"
    assert "super-secret-password" not in response.text
    assert "tok-123456789" not in response.text
    assert items[5]["outcome"] == "sent"
    assert items[5]["payload"]["name"] == "set_relay"
    assert items[5]["payload"]["params"] == {"on": True}
    assert items[5]["command_id"] == command_id
    assert items[6]["command_id"] == command_id
    assert items[6]["outcome"] == "ok"

    # Ascending history with limit + before_id pagination.
    page = client.get(f"/api/v1/devices/{device_id}/mqtt-monitor?limit=2")
    assert page.status_code == 200
    page_body = page.json()
    assert page_body["has_more"] is True
    assert [item["id"] for item in page_body["items"]] == [items[-2]["id"], items[-1]["id"]]
    older = client.get(
        f"/api/v1/devices/{device_id}/mqtt-monitor",
        params={"limit": 3, "before_id": page_body["items"][0]["id"]},
    )
    assert older.status_code == 200
    assert older.json()["has_more"] is True
    assert [item["id"] for item in older.json()["items"]] == [item["id"] for item in items[2:5]]

    missing = client.get(f"/api/v1/devices/{uuid.uuid4()}/mqtt-monitor")
    assert missing.status_code == 404
    assert missing.json()["code"] == "device_not_found"
    invalid = client.get(f"/api/v1/devices/{device_id}/mqtt-monitor?limit=501")
    assert invalid.status_code == 422
    assert client.get(f"/api/v1/devices/{uuid.uuid4()}/mqtt-monitor/stream").status_code == 404


def test_mqtt_monitor_logs_failed_publish_and_updates_command_on_retry(
    client, settings, session_factory, robotfile, clock
) -> None:
    class FailingPublisher(RecordingPublisher):
        def publish(self, topic: str, payload: dict, qos: int = 1) -> None:
            raise RuntimeError("broker unavailable")

    publisher = FailingPublisher()
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue = MemoryQueue(settings, clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("mqtt-fail-0001", robotfile.canonical))
    queue.drain(worker)
    # The device was enrolled before the acknowledgement publish failed.
    with session_factory() as session:
        device = session.scalar(select(Device).where(Device.hardware_uid == "mqtt-fail-0001"))
        assert device is not None
        device_id = device.id
        failed_events = session.scalars(
            select(MqttEvent).where(
                MqttEvent.device_id == device_id,
                MqttEvent.direction == "out",
                MqttEvent.kind == "enroll_ack",
            )
        ).all()
        assert len(failed_events) == 1
        assert failed_events[0].outcome == "failed"
        assert "broker unavailable" in (failed_events[0].error or "")

    # Make device online and create a pending command directly.
    queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
    queue.drain(worker)
    with session_factory() as session:
        from app.commands.service import create_command

        command = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="operator",
            settings=settings,
            now=clock(),
        )
        command_id = command.id

    failing_once = FailingPublisher()
    result = None
    with session_factory() as session:
        try:
            dispatch_command(session, command_id, failing_once, now=clock())
        except RuntimeError:
            pass
    with session_factory() as session:
        failed = session.scalars(
            select(MqttEvent).where(
                MqttEvent.device_id == device_id,
                MqttEvent.direction == "out",
                MqttEvent.kind == "command",
            )
        ).all()
        assert len(failed) == 1
        assert failed[0].outcome == "failed"
        assert failed[0].command_id == str(command_id)
        assert "broker unavailable" in (failed[0].error or "")

    with session_factory() as session:
        result = dispatch_command(session, command_id, RecordingPublisher(), now=clock())
    assert result.status == "sent"
    with session_factory() as session:
        events = session.scalars(
            select(MqttEvent).where(
                MqttEvent.device_id == device_id,
                MqttEvent.direction == "out",
                MqttEvent.kind == "command",
            )
        ).all()
        assert len(events) == 1
        assert events[0].outcome == "sent"
        assert events[0].error is None


def test_mqtt_monitor_sse_replay_and_live_tail(
    client, settings, session_factory, robotfile, clock
) -> None:
    device_id, _token, worker, queue, _publisher = _seed_enroll(
        session_factory, settings, robotfile, clock, hardware_uid="mqtt-sse-0001"
    )
    # Existing events: enroll IN + enroll_ack OUT, replay with after_id=0.
    with client.stream(
        "GET", f"/api/v1/devices/{device_id}/mqtt-monitor/stream?after_id=0"
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-accel-buffering"] == "no"
        lines = []
        data_events = []
        for line in response.iter_lines():
            lines.append(line)
            if line.startswith("data: "):
                data_events.append(json.loads(line[6:]))
            if len(data_events) >= 2:
                break
        assert "retry: 3000" in lines
        assert [event["direction"] for event in data_events] == ["in", "out"]
        assert [line for line in lines if line.startswith("id: ")] == [
            f"id: {data_events[0]['id']}",
            f"id: {data_events[1]['id']}",
        ]

    # Live tail: connect without cursor; only events after connect should stream.
    queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
    with client.stream("GET", f"/api/v1/devices/{device_id}/mqtt-monitor/stream") as response:
        assert response.status_code == 200
        iterator = response.iter_lines()
        first = next(iterator)
        assert first == "retry: 3000"
        # Event inserted after the stream started is delivered on the next poll.
        queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
        queue.drain(worker)
        data = None
        for line in iterator:
            if line.startswith("data: "):
                data = json.loads(line[6:])
                break
        assert data is not None
        assert data["direction"] == "in"
        assert data["kind"] == "heartbeat"
        assert data["outcome"] == "ok"


def test_unknown_device_rejection_is_logged_without_device_id(
    settings, session_factory, clock
) -> None:
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    unknown_id = uuid.uuid4()
    queue.enqueue_topic(f"dm/v1/{unknown_id}/up/heartbeat", heartbeat_envelope(unknown_id))
    queue.drain(worker)
    with session_factory() as session:
        events = session.scalars(select(MqttEvent).where(MqttEvent.kind == "heartbeat")).all()
        assert len(events) == 1
        assert events[0].device_id is None
        assert events[0].direction == "in"
        assert events[0].outcome == "rejected"
        assert events[0].error and "unauthorized" in events[0].error
