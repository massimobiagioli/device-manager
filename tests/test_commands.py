from __future__ import annotations

import copy
import json
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commands.dispatcher import CommandDispatcher, dispatch_command
from app.commands.service import (
    command_timeout_sweep,
    create_command,
    sanitize_issued_by,
    set_device_status,
)
from app.messaging.worker import IngestWorker
from app.persistence.models import Command, Device, Firmware, Hardware, Message
from tests.support import (
    MemoryQueue,
    RecordingPublisher,
    enroll_envelope,
    heartbeat_envelope,
    utc_iso,
)


def _robotfile_with_command(robotfile):
    doc = copy.deepcopy(robotfile.canonical)
    doc["commands"].append(
        {
            "name": "set_level",
            "description": "Set a bounded integer level.",
            "timeout_s": 5,
            "params": [
                {
                    "name": "level",
                    "type": "integer",
                    "required": True,
                    "min": 0,
                    "max": 10,
                },
                {
                    "name": "mode",
                    "type": "enum",
                    "required": False,
                    "values": ["fast", "slow"],
                },
            ],
        }
    )
    from app.descriptor import validate_document

    return validate_document(doc)


def _seed_online(
    session_factory,
    settings,
    robotfile,
    clock,
    *,
    hardware_uid="esp32-command-01",
    online=True,
):
    publisher = RecordingPublisher()
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, publisher, clock=clock)
    queue.enqueue_topic("dm/v1/enroll", enroll_envelope(hardware_uid, robotfile.canonical))
    queue.drain(worker)
    reply = publisher.published[-1][1]
    device_id = uuid.UUID(reply["device_id"])
    if online:
        queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
        queue.drain(worker)
    return device_id, worker, queue, publisher


def _assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == status
    assert body["code"] == code
    assert body["title"]
    assert body["detail"]


def _ack_envelope(device_id, command_id, status="accepted", *, message_id=None, reason=None):
    payload = {"command_id": str(command_id), "status": status}
    if reason is not None:
        payload["reason"] = reason
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "command_ack",
        "device_id": str(device_id),
        "sent_at": "2026-12-17T12:00:00Z",
        "payload": payload,
    }


def _result_envelope(
    device_id,
    command_id,
    status="succeeded",
    *,
    message_id=None,
    result=None,
    error=None,
):
    payload = {"command_id": str(command_id), "status": status}
    if result is not None:
        payload["result"] = result
    if error is not None:
        payload["error"] = error
    return {
        "spec_version": "1",
        "message_id": message_id or str(uuid.uuid4()),
        "type": "command_result",
        "device_id": str(device_id),
        "sent_at": "2026-12-17T12:00:00Z",
        "payload": payload,
    }


def test_command_api_validation_lifecycle_and_queue_enqueue(
    client, settings, session_factory, robotfile, clock, command_queue
) -> None:
    descriptor = _robotfile_with_command(robotfile)
    device_id, _, _, _ = _seed_online(
        session_factory, settings, descriptor, clock, hardware_uid="esp32-api-command-01"
    )

    response = client.post(
        f"/api/v1/devices/{device_id}/commands",
        headers={"X-Operator-Id": "alice"},
        json={"name": "set_relay", "params": {"on": True}},
    )
    assert response.status_code == 202, response.text
    accepted = response.json()
    command_id = accepted["command_id"]
    assert accepted["status"] == "pending"
    assert accepted["expires_at"].endswith("Z")
    assert len(command_queue.ready) == 1
    queued = json.loads(command_queue.ready[0].body)
    assert queued == {"command_id": command_id}

    detail = client.get(f"/api/v1/commands/{command_id}").json()
    assert detail["id"] == command_id
    assert detail["device_id"] == str(device_id)
    assert detail["descriptor_id"] == str(
        session_factory().get(Device, device_id).active_descriptor_id
    )
    assert detail["name"] == "set_relay"
    assert detail["params"] == {"on": True}
    assert detail["status"] == "pending"
    # X-Operator-Id is client-controlled and must not be trusted for audit.
    assert detail["issued_by"] == "operator"
    assert detail["attempts"] == 0
    assert detail["sent_at"] is None and detail["completed_at"] is None
    issued_at = detail["issued_at"]
    expected = clock.current + timedelta(seconds=10)
    assert detail["expires_at"] == utc_iso(expected)
    assert issued_at == utc_iso(clock.current)

    listing = client.get(f"/api/v1/devices/{device_id}/commands").json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == command_id
    assert (
        client.get(f"/api/v1/devices/{device_id}/commands", params={"status": "pending"}).json()[
            "total"
        ]
        == 1
    )
    assert (
        client.get(f"/api/v1/devices/{device_id}/commands", params={"status": "sent"}).json()[
            "total"
        ]
        == 0
    )
    _assert_problem(
        client.get(f"/api/v1/devices/{device_id}/commands", params={"status": "nope"}),
        422,
        "invalid_query",
    )

    # Unknown command and invalid params never queue anything.
    before_ready = len(command_queue.ready)
    before_count = int(session_factory().scalar(select(func.count()).select_from(Command)) or 0)
    _assert_problem(
        client.post(
            f"/api/v1/devices/{device_id}/commands",
            json={"name": "does_not_exist", "params": {}},
        ),
        422,
        "unknown_command",
    )
    for params in (
        {},
        {"on": "yes"},
        {"on": True, "extra": 1},
        {"level": 11},
        {"level": 3, "mode": "warp"},
    ):
        name = "set_relay" if "on" in params or params == {} else "set_level"
        response = client.post(
            f"/api/v1/devices/{device_id}/commands",
            json={"name": name, "params": params},
        )
        _assert_problem(response, 422, "invalid_params")
        body = response.json()
        assert body["errors"]
        assert body["errors"][0]["path"].startswith("params.")
    assert len(command_queue.ready) == before_ready
    assert (
        int(session_factory().scalar(select(func.count()).select_from(Command)) or 0)
        == before_count
    )

    # Valid bounded integer + optional enum.
    response = client.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": "set_level", "params": {"level": 4}},
    )
    assert response.status_code == 202

    _assert_problem(
        client.post(
            f"/api/v1/devices/{uuid.uuid4()}/commands",
            json={"name": "set_relay", "params": {"on": True}},
        ),
        404,
        "device_not_found",
    )
    _assert_problem(client.get(f"/api/v1/commands/{uuid.uuid4()}"), 404, "command_not_found")
    _assert_problem(client.get("/api/v1/commands/not-a-uuid"), 422, "invalid_request")
    _assert_problem(
        client.post(
            f"/api/v1/devices/{device_id}/commands",
            json={"name": "set_relay", "params": {"on": True}, "unknown": 1},
        ),
        422,
        "invalid_request",
    )


def test_offline_disabled_and_enable_transitions_for_commands(
    client, settings, session_factory, robotfile, clock, command_queue
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory,
        settings,
        robotfile,
        clock,
        hardware_uid="esp32-guard-0001",
        online=False,
    )
    _assert_problem(
        client.post(
            f"/api/v1/devices/{device_id}/commands",
            json={"name": "set_relay", "params": {"on": True}},
        ),
        409,
        "device_offline",
    )

    # PATCH disable/enable validation and state.
    _assert_problem(
        client.patch(f"/api/v1/devices/{device_id}", json={"status": "broken"}),
        422,
        "invalid_status",
    )
    _assert_problem(
        client.patch(f"/api/v1/devices/{device_id}", json={"status": "disabled", "x": 1}),
        422,
        "invalid_request",
    )
    _assert_problem(
        client.patch(f"/api/v1/devices/{uuid.uuid4()}", json={"status": "disabled"}),
        404,
        "device_not_found",
    )

    disabled = client.patch(f"/api/v1/devices/{device_id}", json={"status": "disabled"})
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"
    assert disabled.json()["online"] is False
    _assert_problem(
        client.post(
            f"/api/v1/devices/{device_id}/commands",
            json={"name": "set_relay", "params": {"on": True}},
        ),
        409,
        "device_disabled",
    )
    assert (
        client.get(f"/api/v1/devices/{device_id}/messages", params={"kind": "command_ack"}).json()[
            "total"
        ]
        == 0
    )

    # Enabling returns the device offline until a fresh valid message arrives.
    enabled = client.patch(f"/api/v1/devices/{device_id}", json={"status": "active"})
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "active"
    assert enabled.json()["online"] is False
    _assert_problem(
        client.post(
            f"/api/v1/devices/{device_id}/commands",
            json={"name": "set_relay", "params": {"on": True}},
        ),
        409,
        "device_offline",
    )

    # A heartbeat brings it online and commands are accepted.
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, RecordingPublisher(), clock=clock)
    queue.enqueue_topic(f"dm/v1/{device_id}/up/heartbeat", heartbeat_envelope(device_id))
    queue.drain(worker)
    assert client.get(f"/api/v1/devices/{device_id}").json()["online"] is True
    response = client.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": "set_relay", "params": {"on": True}},
    )
    assert response.status_code == 202
    assert len(command_queue.ready) == 1


def test_command_publish_failure_returns_503_and_marks_failed(
    client, settings, session_factory, robotfile, clock, command_publisher
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-pubfail-01"
    )
    command_publisher.fail_next = True
    response = client.post(
        f"/api/v1/devices/{device_id}/commands",
        json={"name": "set_relay", "params": {"on": True}},
    )
    _assert_problem(response, 503, "command_queue_unavailable")
    with session_factory() as session:
        command = session.scalar(select(Command))
        assert command is not None
        assert command.status == "failed"
        assert command.error == "Command queue unavailable"
        assert command.completed_at == clock.current
    # The failed command does not leave a stale queue message.
    assert len(command_publisher.queue.ready) == 0


def test_dispatch_lifecycle_and_expiry_paths(
    settings, session_factory, robotfile, clock, command_queue
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-dispatch-01"
    )
    with session_factory() as session:
        command = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        command_id = command.id
    publisher = RecordingPublisher()
    dispatcher = CommandDispatcher(session_factory, settings, publisher, clock=clock)
    command_queue.enqueue_command(command_id)
    assert command_queue.drain(dispatcher) == 1
    assert len(publisher.published) == 1
    topic, payload, qos = publisher.published[0]
    assert topic == f"dm/v1/{device_id}/down/command"
    assert qos == 1
    assert payload["spec_version"] == "1"
    assert payload["command_id"] == str(command_id)
    assert payload["device_id"] == str(device_id)
    assert payload["name"] == "set_relay"
    assert payload["params"] == {"on": True}
    assert payload["issued_at"] == utc_iso(clock.current)
    assert payload["expires_at"] == utc_iso(clock.current + timedelta(seconds=10))
    with session_factory() as session:
        command = session.get(Command, command_id)
        assert command.status == "sent"
        assert command.sent_at == clock.current
        assert command.attempts == 1
    assert command_queue.acked == [1]

    # Redelivery of the command_id after sent does not publish again.
    command_queue.enqueue_command(command_id)
    assert command_queue.drain(dispatcher) == 1
    assert len(publisher.published) == 1
    with session_factory() as session:
        assert session.get(Command, command_id).status == "sent"

    # Expired pending command is marked timeout without publishing.
    with session_factory() as session:
        expired = create_command(
            session,
            device_id,
            name="read_sensor",
            params={},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        expired_id = expired.id
    clock.advance(6)
    command_queue.enqueue_command(expired_id)
    assert command_queue.drain(dispatcher) == 1
    assert len(publisher.published) == 1
    with session_factory() as session:
        row = session.get(Command, expired_id)
        assert row.status == "timeout"
        assert row.completed_at == clock.current

    # Disabling a device after issuance prevents dispatch and fails the command.
    clock.advance(1)
    with session_factory() as session:
        queued = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": False},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        queued_id = queued.id
        set_device_status(session, device_id, "disabled", now=clock.current)
    command_queue.enqueue_command(queued_id)
    assert command_queue.drain(dispatcher) == 1
    assert len(publisher.published) == 1
    with session_factory() as session:
        row = session.get(Command, queued_id)
        assert row.status == "failed"
        assert row.error == "Device unavailable before dispatch"


def test_publish_crash_retry_and_redelivery_duplicate_publish_assumption(
    settings, session_factory, robotfile, clock, command_queue
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-crash-0001"
    )
    with session_factory() as session:
        command = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        command_id = command.id
    publisher = RecordingPublisher()
    dispatcher = CommandDispatcher(session_factory, settings, publisher, clock=clock)

    # Simulate a crash after MQTT publish and before the sent commit.
    crashed = {"triggered": False}

    def fail_sent_commit(session: Session) -> None:
        if crashed["triggered"]:
            return
        if any(isinstance(obj, Command) and obj.status == "sent" for obj in session.dirty):
            crashed["triggered"] = True
            raise RuntimeError("crash after publish")

    from sqlalchemy import event

    event.listen(Session, "before_commit", fail_sent_commit)
    try:
        command_queue.enqueue_command(command_id)
        assert command_queue.deliver_one(dispatcher) is True
    finally:
        event.remove(Session, "before_commit", fail_sent_commit)
    assert crashed["triggered"] is True
    assert len(publisher.published) == 1
    assert command_queue.nacked == [(1, True)]
    with session_factory() as session:
        assert session.get(Command, command_id).status == "pending"

    # Retry publishes the same command_id again; in DB it becomes sent once.
    assert command_queue.drain(dispatcher) == 1
    assert len(publisher.published) == 2
    assert publisher.published[0][1]["command_id"] == publisher.published[1][1]["command_id"]
    with session_factory() as session:
        row = session.get(Command, command_id)
        assert row.status == "sent"
        assert row.attempts == 1
    assert command_queue.nacked == [(1, True)]
    assert command_queue.acked[-1] == 1


def test_command_ack_result_state_machine_duplicate_and_late_events(
    settings, session_factory, robotfile, clock, command_queue
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-events-0001"
    )
    queue = MemoryQueue(settings, clock)
    worker = IngestWorker(session_factory, settings, RecordingPublisher(), clock=clock)
    dispatcher = CommandDispatcher(session_factory, settings, RecordingPublisher(), clock=clock)

    def issue_and_dispatch(name, params):
        with session_factory() as session:
            command = create_command(
                session,
                device_id,
                name=name,
                params=params,
                issued_by="tester",
                settings=settings,
                now=clock.current,
            )
            command_id = command.id
        command_queue.enqueue_command(command_id)
        command_queue.drain(dispatcher)
        return command_id

    # accepted ack -> acked -> succeeded
    success_id = issue_and_dispatch("set_relay", {"on": True})
    ack_message_id = str(uuid.uuid4())
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-ack",
        _ack_envelope(device_id, success_id, "accepted", message_id=ack_message_id),
    )
    queue.drain(worker)
    with session_factory() as session:
        row = session.get(Command, success_id)
        assert row.status == "acked"
        assert row.acked_at == clock.current
    # Duplicate delivery of the same message_id is ignored.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-ack",
        _ack_envelope(device_id, success_id, "accepted", message_id=ack_message_id),
    )
    queue.drain(worker)
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-result",
        _result_envelope(
            device_id,
            success_id,
            "succeeded",
            result={"relay": True},
            message_id=str(uuid.uuid4()),
        ),
    )
    queue.drain(worker)
    with session_factory() as session:
        row = session.get(Command, success_id)
        assert row.status == "succeeded"
        assert row.result == {"relay": True}
        assert row.completed_at == clock.current
        assert row.error is None

    # ack rejected -> failed with reason
    clock.advance(1)
    rejected_id = issue_and_dispatch("set_relay", {"on": False})
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-ack",
        _ack_envelope(device_id, rejected_id, "rejected", reason="relay locked"),
    )
    queue.drain(worker)
    with session_factory() as session:
        row = session.get(Command, rejected_id)
        assert row.status == "failed"
        assert row.error == "relay locked"
        assert row.acked_at == clock.current

    # failed result
    clock.advance(1)
    failed_id = issue_and_dispatch("read_sensor", {})
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-result",
        _result_envelope(
            device_id,
            failed_id,
            "failed",
            result={"reason": "sensor"},
            error="sensor failure",
        ),
    )
    queue.drain(worker)
    with session_factory() as session:
        row = session.get(Command, failed_id)
        assert row.status == "failed"
        assert row.error == "sensor failure"
        assert row.result == {"reason": "sensor"}

    # Timeout sweep, then a late result does not overwrite terminal status.
    clock.advance(1)
    timed_out_id = issue_and_dispatch("set_relay", {"on": True})
    clock.advance(11)
    with session_factory() as session:
        result = command_timeout_sweep(session, settings, now=clock.current)
        assert timed_out_id in result.timed_out
    with session_factory() as session:
        row = session.get(Command, timed_out_id)
        assert row.status == "timeout"
        assert row.completed_at == clock.current
        assert row.error == "Command timed out"
    late_message_id = str(uuid.uuid4())
    late_payload = _result_envelope(
        device_id,
        timed_out_id,
        "succeeded",
        result={"late": True},
        message_id=late_message_id,
    )
    queue.enqueue_topic(f"dm/v1/{device_id}/up/command-result", late_payload)
    queue.drain(worker)
    with session_factory() as session:
        row = session.get(Command, timed_out_id)
        assert row.status == "timeout"
        assert row.completed_at < clock.current or row.completed_at <= clock.current
        assert row.late_result == late_payload["payload"]
        assert row.late_result_at == clock.current
    # Duplicate late event does not add another message row.
    queue.enqueue_topic(f"dm/v1/{device_id}/up/command-result", late_payload)
    queue.drain(worker)
    with session_factory() as session:
        count = int(
            session.scalar(
                select(func.count())
                .select_from(Message)
                .where(Message.message_id == uuid.UUID(late_message_id))
            )
            or 0
        )
        assert count == 1

    # Unknown command and malformed command event are rejected without retries.
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-ack",
        _ack_envelope(device_id, uuid.uuid4(), "accepted"),
    )
    queue.enqueue_topic(
        f"dm/v1/{device_id}/up/command-ack",
        {
            "spec_version": "1",
            "message_id": str(uuid.uuid4()),
            "type": "command_ack",
            "device_id": str(device_id),
            "sent_at": "2026-12-17T12:00:00Z",
            "payload": {"command_id": "not-a-uuid", "status": "accepted"},
        },
    )
    queue.drain(worker)
    assert queue.dlq == []
    assert queue.retry_scheduled == []
    with session_factory() as session:
        rejected = session.scalars(
            select(Message).where(
                Message.device_id == device_id,
                Message.kind == "command_ack",
                Message.outcome == "rejected",
            )
        ).all()
        assert len(rejected) == 2


def test_command_timeout_sweep_logs_and_ignores_unexpired_and_terminal(
    settings, session_factory, robotfile, clock, caplog
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-sweep-0001"
    )
    caplog.set_level("INFO")
    with session_factory() as session:
        first = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        first_id = first.id
        clock.advance(11)
        second = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="tester",
            settings=settings,
            now=clock.current,
        )
        second_id = second.id
        result = command_timeout_sweep(session, settings, now=clock.current)
        assert result.timed_out == [first_id]
        assert session.get(Command, second_id).status == "pending"
    assert any(getattr(record, "event", None) == "command_timeout" for record in caplog.records)
    with session_factory() as session:
        assert session.get(Command, first_id).status == "timeout"
        # Sweeping again is idempotent.
        result = command_timeout_sweep(session, settings, now=clock.current)
        assert result.timed_out == []


def test_issued_by_uses_only_configured_authenticated_principal(
    client, settings, session_factory, robotfile, clock, command_queue
) -> None:
    descriptor = _robotfile_with_command(robotfile)
    device_id, _, _, _ = _seed_online(
        session_factory, settings, descriptor, clock, hardware_uid="esp32-api-command-02"
    )
    spoofed = client.post(
        f"/api/v1/devices/{device_id}/commands",
        headers={
            "X-Operator-Id": "mallory",
            "X-Authenticated-User": "eve",
            "X-Device-Manager-CSRF": "1",
        },
        json={"name": "set_relay", "params": {"on": True}},
    )
    assert spoofed.status_code == 202
    spoofed_detail = client.get(f"/api/v1/commands/{spoofed.json()['command_id']}").json()
    assert spoofed_detail["issued_by"] == "operator"

    settings.authenticated_operator_header = "X-Authenticated-User"
    trusted = client.post(
        f"/api/v1/devices/{device_id}/commands",
        headers={
            "X-Operator-Id": "mallory",
            "X-Authenticated-User": "  alice  ",
            "X-Device-Manager-CSRF": "1",
        },
        json={"name": "set_relay", "params": {"on": False}},
    )
    assert trusted.status_code == 202
    trusted_detail = client.get(f"/api/v1/commands/{trusted.json()['command_id']}").json()
    assert trusted_detail["issued_by"] == "alice"
    assert sanitize_issued_by("") == "operator"
    assert sanitize_issued_by(" bad\x00name\n") == "badname"
    assert len(sanitize_issued_by("x" * 300)) == 128


def test_dispatcher_fails_command_if_device_becomes_incompatible(
    settings, session_factory, robotfile, clock
) -> None:
    device_id, _, _, _ = _seed_online(
        session_factory, settings, robotfile, clock, hardware_uid="esp32-dispatch-incompat-1"
    )
    with session_factory() as session:
        command = create_command(
            session,
            device_id,
            name="set_relay",
            params={"on": True},
            issued_by="operator",
            settings=settings,
            now=clock.current,
        )
        command_id = command.id
        hardware = session.scalar(select(Hardware).where(Hardware.code == "esp32"))
        assert hardware is not None
        firmware = session.scalar(
            select(Firmware).where(Firmware.hardware_id == hardware.id, Firmware.version == "1.0.0")
        )
        assert firmware is not None
        firmware.active = False
        session.commit()
        result = dispatch_command(
            session,
            command_id,
            RecordingPublisher(),
            now=clock.current,
        )
        assert result.status == "failed"
        assert result.command_status == "failed"
        command = session.get(Command, command_id)
        assert command is not None
        assert command.error == "Device incompatible before dispatch"
