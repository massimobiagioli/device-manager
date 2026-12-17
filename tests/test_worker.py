from __future__ import annotations

import uuid

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

import app.messaging.worker as worker_module
from app.messaging.worker import IngestWorker
from app.persistence.models import Device, Message, RobotFileVersion
from tests.support import (
    MemoryQueue,
    enroll_envelope,
    register_envelope,
)


def _worker(settings, session_factory, publisher, clock) -> IngestWorker:
    return IngestWorker(session_factory, settings, publisher, clock=clock)


def _count(session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_duplicate_enroll_message_is_processed_once(
    settings, session_factory, robotfile, clock, publisher
) -> None:
    queue = MemoryQueue(settings, clock)
    worker = _worker(settings, session_factory, publisher, clock)
    envelope = enroll_envelope("esp32-dup-000001", robotfile.canonical)

    queue.enqueue_topic("dm/v1/enroll", envelope)
    queue.enqueue_topic("dm/v1/enroll", envelope)
    assert queue.drain(worker) == 2

    assert len(queue.acked) == 2
    assert len(publisher.published) == 2
    first_topic, first_payload, _ = publisher.published[0]
    second_topic, second_payload, _ = publisher.published[1]
    assert first_topic == second_topic == "dm/v1/enroll/esp32-dup-000001/reply"
    assert first_payload["status"] == "accepted"
    assert "device_token" in first_payload
    assert second_payload["status"] == "rejected"
    assert second_payload["error"]["code"] == "already_enrolled"
    assert "device_token" not in second_payload

    with session_factory() as session:
        assert _count(session, Device) == 1
        assert _count(session, RobotFileVersion) == 1
        assert _count(session, Message) == 1


def test_invalid_robotfile_worker_acknowledges_rejected_without_retry(
    settings, session_factory, clock, publisher
) -> None:
    queue = MemoryQueue(settings, clock)
    worker = _worker(settings, session_factory, publisher, clock)
    broken = {
        "robotfile": "1",
        "name": "broken-device",
        "hardware": "esp32",
        "firmware_version": "1.0.0",
        "heartbeat_interval_s": 30,
        "channels": [],
        "commands": [],
    }
    queue.enqueue_topic(
        "dm/v1/enroll",
        enroll_envelope("esp32-broken-001", broken),
    )
    queue.drain(worker)

    assert len(queue.acked) == 1
    assert queue.retry_scheduled == []
    assert queue.dlq == []
    topic, payload, _ = publisher.published[0]
    assert topic == "dm/v1/enroll/esp32-broken-001/reply"
    assert payload["status"] == "rejected"
    assert payload["error"]["code"] == "invalid_robotfile"
    with session_factory() as session:
        assert _count(session, Device) == 0
        assert _count(session, Message) == 1


def test_malformed_envelope_is_acked_and_never_looped(
    settings, session_factory, clock, publisher
) -> None:
    queue = MemoryQueue(settings, clock)
    worker = _worker(settings, session_factory, publisher, clock)
    queue.enqueue_raw(b"{not-json", "dm.v1.enroll")
    queue.drain(worker)
    assert len(queue.acked) == 1
    assert queue.retry_scheduled == []
    assert queue.dlq == []
    assert publisher.published == []


def test_transient_failure_is_retried_after_backoff_then_succeeds(
    settings, session_factory, robotfile, clock, publisher, monkeypatch
) -> None:
    queue = MemoryQueue(settings, clock)
    worker = _worker(settings, session_factory, publisher, clock)
    original_enroll = worker_module.enroll
    calls = {"count": 0}

    def flaky_enroll(session, envelope, settings_arg, *, now=None):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("transient database hiccup")
        return original_enroll(session, envelope, settings_arg, now=now)

    monkeypatch.setattr(worker_module, "enroll", flaky_enroll)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-retry-0001", robotfile.canonical))

    queue.drain(worker)
    assert len(queue.retry_scheduled) == 1
    assert queue.dlq == []
    assert len(queue.acked) == 1
    assert len(publisher.published) == 0
    with session_factory() as session:
        assert _count(session, Device) == 0

    # Backoff [1, 5, 25]: not ready before 1s.
    clock.advance(0.5)
    assert queue.promote_retries() == 0
    clock.advance(0.5)
    assert queue.promote_retries() == 1
    scheduled = queue.retry_scheduled[0] if queue.retry_scheduled else None
    assert scheduled is None
    queued_delivery = queue.ready[0]
    assert queued_delivery.headers["x-dm-original-topic"] == "dm.v1.enroll"
    assert queued_delivery.headers["x-dm-retry-count"] == 1

    queue.drain(worker)
    assert calls["count"] == 2
    assert queue.dlq == []
    assert len(queue.acked) == 2
    assert len(publisher.published) == 1
    assert publisher.published[0][1]["status"] == "accepted"
    with session_factory() as session:
        assert _count(session, Device) == 1
        assert _count(session, Message) == 1


def test_poison_message_lands_in_dlq_after_three_attempts(
    settings, session_factory, robotfile, clock, publisher, monkeypatch
) -> None:
    queue = MemoryQueue(settings, clock)
    worker = _worker(settings, session_factory, publisher, clock)
    calls = {"count": 0}

    def always_fails(session, envelope, settings_arg, *, now=None):
        calls["count"] += 1
        raise RuntimeError("poison payload")

    monkeypatch.setattr(worker_module, "enroll", always_fails)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-poison-001", robotfile.canonical))
    queue.drain(worker)
    assert calls["count"] == 1
    assert queue.events[-1] == ("ack", 1)
    assert queue.events[-2] == ("retry", 1)
    clock.advance(1)
    assert queue.promote_retries() == 1
    queue.drain(worker)
    assert calls["count"] == 2
    assert queue.events[-1] == ("ack", 2)
    assert queue.events[-2] == ("retry", 2)
    assert len(queue.dlq) == 0

    clock.advance(5)
    assert queue.promote_retries() == 1
    queue.drain(worker)
    assert calls["count"] == 3
    assert len(queue.dlq) == 1
    assert queue.retry_scheduled == []
    assert len(queue.ready) == 0
    dlq_item = queue.dlq[0]
    assert dlq_item.headers["x-dm-attempts"] == 3
    assert dlq_item.headers["x-dm-original-topic"] == "dm.v1.enroll"
    assert "poison payload" in dlq_item.headers["x-dm-dlq-reason"]
    assert queue.events[-1][0] == "ack"
    assert queue.events[-2][0] == "dlq"


def test_ack_happens_after_database_commit(
    settings, engine, session_factory, robotfile, clock, publisher
) -> None:
    order: list[str] = []

    def record_commit(connection) -> None:
        order.append("commit")

    event.listen(Session, "after_commit", record_commit)
    try:
        queue = MemoryQueue(settings, clock)
        original_ack = queue.ack

        def recording_ack(tag) -> None:
            order.append("ack")
            original_ack(tag)

        queue.ack = recording_ack  # type: ignore[method-assign]
        worker = _worker(settings, session_factory, publisher, clock)
        queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-commit-01", robotfile.canonical))
        queue.drain(worker)
        assert order.index("commit") < order.index("ack")
    finally:
        event.remove(Session, "after_commit", record_commit)


def test_commit_failure_rolls_back_and_schedules_retry(
    settings, engine, session_factory, robotfile, clock, publisher
) -> None:
    def fail_commit(session) -> None:
        raise RuntimeError("database commit failed")

    event.listen(Session, "before_commit", fail_commit)
    try:
        queue = MemoryQueue(settings, clock)
        worker = _worker(settings, session_factory, publisher, clock)
        queue.enqueue_topic(
            "dm/v1/enroll", enroll_envelope("esp32-commit-fail", robotfile.canonical)
        )
        queue.drain(worker)
        assert len(queue.retry_scheduled) == 1
        assert queue.dlq == []
        with session_factory() as session:
            assert _count(session, Device) == 0
            assert _count(session, Message) == 0
    finally:
        event.remove(Session, "before_commit", fail_commit)


def test_register_reply_and_unknown_message_type_handling(
    settings, session_factory, robotfile, clock, publisher
) -> None:
    queue = MemoryQueue(settings, clock)
    worker = _worker(settings, session_factory, publisher, clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope("esp32-register-1", robotfile.canonical))
    queue.drain(worker)
    device_id = uuid.UUID(publisher.published[0][1]["device_id"])

    # Unknown device register -> rejected ack with unauthorized.
    unknown_id = uuid.uuid4()
    queue.enqueue_topic(
        f"dm/v1/{unknown_id}/up/register",
        register_envelope(unknown_id, robotfile.canonical),
    )
    queue.drain(worker)
    assert publisher.published[-1][0] == f"dm/v1/{unknown_id}/down/register-ack"
    assert publisher.published[-1][1]["status"] == "rejected"
    assert publisher.published[-1][1]["error"]["code"] == "unauthorized"

    # Channel data is a valid M1 envelope type but out of scope until M2.
    channel_envelope = {
        "spec_version": "1",
        "message_id": str(uuid.uuid4()),
        "type": "channel_data",
        "device_id": str(device_id),
        "channel": "telemetry",
        "sent_at": "2026-12-17T12:00:00Z",
        "payload": {"temperature": 20.5, "relay_on": True},
    }
    queue.enqueue_topic(f"dm/v1/{device_id}/up/channel/telemetry", channel_envelope)
    queue.drain(worker)
    assert queue.dlq == []
    assert queue.retry_scheduled == []
