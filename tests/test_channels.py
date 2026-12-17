from __future__ import annotations

import copy
import json
import uuid

from sqlalchemy import select

from app.descriptor import validate_document
from app.messaging.envelope import parse_envelope
from app.messaging.errors import EnvelopeError
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, Message
from tests.support import (
    MemoryQueue,
    RecordingPublisher,
    enroll_envelope,
)


def _enroll_device(session_factory, settings, robotfile, clock, hardware_uid):
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope(hardware_uid, robotfile.canonical))
    queue.drain(worker)
    reply = publisher.published[-1][1]
    return uuid.UUID(reply["device_id"]), worker, queue, publisher


def _channel_envelope(device_id, channel, payload, *, message_id=None):
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "channel_data",
        "device_id": str(device_id),
        "channel": channel,
        "sent_at": "2026-12-17T12:00:00Z",
        "payload": payload,
    }


def test_channel_data_valid_for_all_field_types_and_updates_contact(
    settings, session_factory, robotfile, clock
) -> None:
    device_id, worker, queue, publisher = _enroll_device(
        session_factory, settings, robotfile, clock, "esp32-channel-01"
    )
    clock.advance(5)
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/channel/telemetry",
        _channel_envelope(
            device_id,
            "telemetry",
            {"temperature": 21.5, "relay_on": True},
        ),
    )
    queue.drain(worker)
    assert queue.dlq == []
    assert queue.retry_scheduled == []

    with session_factory() as session:
        device = session.get(Device, device_id)
        assert device is not None
        assert device.last_seen_at == clock.current
        rows = session.scalars(
            select(Message).where(Message.device_id == device_id, Message.kind == "channel_data")
        ).all()
        assert len(rows) == 1
        row = rows[0]
        assert row.channel == "telemetry"
        assert row.outcome == "ok"
        assert row.error is None
        assert row.payload == {"temperature": 21.5, "relay_on": True}

    # String, enum and optional field handling.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/channel/events",
        _channel_envelope(
            device_id,
            "events",
            {"severity": "warning", "code": "E-7"},
        ),
    )
    queue.drain(worker)
    with session_factory() as session:
        rows = session.scalars(
            select(Message).where(Message.device_id == device_id, Message.channel == "events")
        ).all()
        assert len(rows) == 1
        assert rows[0].outcome == "ok"


def test_integer_field_constraints_and_bounds(settings, session_factory, robotfile, clock) -> None:
    doc = copy.deepcopy(robotfile.canonical)
    doc["name"] = "integer-device"
    doc["channels"][0]["fields"].append(
        {
            "key": "counter",
            "type": "integer",
            "required": True,
            "min": 0,
            "max": 10,
        }
    )
    descriptor = validate_document(doc)
    device_id, worker, queue, publisher = _enroll_device(
        session_factory, settings, descriptor, clock, "esp32-integer-01"
    )
    valid = _channel_envelope(
        device_id,
        "telemetry",
        {"temperature": 20, "relay_on": False, "counter": 7},
    )
    queue.enqueue_topic(f"dm/v1/{device_id}/up/channel/telemetry", valid)
    queue.drain(worker)

    invalid_cases = [
        {"temperature": 20, "relay_on": False, "counter": 11},
        {"temperature": 20, "relay_on": False, "counter": 1.5},
        {"temperature": 20, "relay_on": False, "counter": True},
        {"temperature": 20, "relay_on": False, "counter": "7"},
    ]
    for payload in invalid_cases:
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/channel/telemetry",
            _channel_envelope(device_id, "telemetry", payload),
        )
    queue.drain(worker)
    with session_factory() as session:
        rows = session.scalars(
            select(Message)
            .where(Message.device_id == device_id, Message.kind == "channel_data")
            .order_by(Message.id.asc())
        ).all()
        assert len(rows) == 5
        assert rows[0].outcome == "ok"
        for row in rows[1:]:
            assert row.outcome == "rejected"
            error = json.loads(row.error or "{}")
            assert error["code"] in {"invalid_type", "out_of_range"}
            assert error["path"].startswith("payload.counter")


def test_channel_rejections_missing_wrong_type_range_extra_and_undeclared(
    settings, session_factory, robotfile, clock, caplog
) -> None:
    device_id, worker, queue, publisher = _enroll_device(
        session_factory, settings, robotfile, clock, "esp32-channel-bad"
    )
    initial_seen = None
    with session_factory() as session:
        initial_seen = session.get(Device, device_id).last_seen_at
    caplog.set_level("INFO")
    invalid_payloads = [
        ("telemetry", {"temperature": 20.0}),
        ("telemetry", {"temperature": "hot", "relay_on": True}),
        ("telemetry", {"temperature": 100, "relay_on": True}),
        ("telemetry", {"temperature": -50, "relay_on": True}),
        ("telemetry", {"temperature": 20.0, "relay_on": True, "extra": 1}),
        ("events", {"severity": "critical", "code": "x"}),
        ("events", {"severity": "info", "code": "x" * 65}),
        ("events", {"severity": "info", "code": "ok", "message": 5}),
    ]
    for channel, payload in invalid_payloads:
        queue.enqueue_topic(
            f"dm/v1/{device_id}/up/channel/{channel}",
            _channel_envelope(device_id, channel, payload),
        )
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/channel/unknown",
        _channel_envelope(device_id, "unknown", {"x": 1}),
    )
    queue.drain(worker)
    assert queue.dlq == []
    assert queue.retry_scheduled == []
    with session_factory() as session:
        device = session.get(Device, device_id)
        assert device.last_seen_at == initial_seen
        rows = session.scalars(
            select(Message).where(Message.device_id == device_id, Message.kind == "channel_data")
        ).all()
        assert len(rows) == len(invalid_payloads) + 1
        assert all(row.outcome == "rejected" for row in rows)
        codes = {json.loads(row.error or "{}")["code"] for row in rows}
        assert {"missing_field", "invalid_type", "out_of_range", "unknown_field"} <= codes
        assert "invalid_enum" in codes
        assert "invalid_length" in codes
        assert "undeclared_channel" in codes
    assert any(getattr(record, "event", None) == "channel_rejected" for record in caplog.records)


def test_channel_duplicate_message_id_processed_once_and_disabled_rejected(
    settings, session_factory, robotfile, clock
) -> None:
    device_id, worker, queue, publisher = _enroll_device(
        session_factory, settings, robotfile, clock, "esp32-channel-dup"
    )
    fixed_id = str(uuid.uuid4())
    envelope = _channel_envelope(
        device_id,
        "telemetry",
        {"temperature": 20.0, "relay_on": True},
        message_id=fixed_id,
    )
    queue.enqueue_topic(f"dm/v1/{device_id}/up/channel/telemetry", envelope)
    queue.enqueue_topic(f"dm/v1/{device_id}/up/channel/telemetry", envelope)
    queue.drain(worker)
    with session_factory() as session:
        rows = session.scalars(
            select(Message).where(Message.device_id == device_id, Message.kind == "channel_data")
        ).all()
        assert len(rows) == 1
        assert rows[0].outcome == "ok"
        device = session.get(Device, device_id)
        device.status = "disabled"
        session.commit()

    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/channel/telemetry",
        _channel_envelope(device_id, "telemetry", {"temperature": 20.0, "relay_on": True}),
    )
    queue.drain(worker)
    with session_factory() as session:
        rows = session.scalars(
            select(Message)
            .where(Message.device_id == device_id, Message.kind == "channel_data")
            .order_by(Message.id.asc())
        ).all()
        assert len(rows) == 2
        assert rows[1].outcome == "rejected"
        assert json.loads(rows[1].error or "{}")["code"] == "device_disabled"


def test_oversized_channel_payload_is_rejected_before_queue_processing(settings, robotfile) -> None:
    device_id = uuid.uuid4()
    envelope = _channel_envelope(
        device_id,
        "events",
        {"severity": "info", "code": "x", "message": "y" * (20 * 1024)},
    )
    body = json.dumps(envelope)
    try:
        parse_envelope(
            body,
            f"dm/v1/{device_id}/up/channel/events",
            max_payload_bytes=settings.max_normal_payload_bytes,
            max_descriptor_payload_bytes=settings.max_descriptor_payload_bytes,
        )
    except EnvelopeError as exc:
        assert "size limit" in exc.message
    else:
        raise AssertionError("oversized channel payload was accepted")
