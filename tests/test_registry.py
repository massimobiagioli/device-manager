from __future__ import annotations

import copy
import hashlib
import json
import uuid

from sqlalchemy import func, select

from app.messaging import parse_envelope
from app.messaging.envelope import routing_key
from app.persistence.models import (
    Device,
    DeviceCredential,
    DeviceState,
    Message,
    RobotFileVersion,
)
from app.registry import enroll, heartbeat, register_device, verify_device_token
from tests.support import enroll_envelope, heartbeat_envelope, register_envelope


def _envelope(topic: str, payload: dict):
    return parse_envelope(
        json.dumps(payload, separators=(",", ":")).encode(),
        routing_key(topic),
    )


def _count(session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _enroll(
    session_factory, settings, robotfile, now, *, hardware_uid="esp32-a1b2c3d4e5f6", message_id=None
):
    envelope = _envelope(
        "dm/v1/enroll",
        enroll_envelope(hardware_uid, robotfile.canonical, message_id=message_id),
    )
    with session_factory() as session:
        result = enroll(session, envelope, settings, now=now)
    return result, envelope


def _modified(robotfile, **changes) -> dict:
    document = copy.deepcopy(robotfile.canonical)
    document.update(changes)
    return document


def test_enroll_valid_creates_rows_and_stores_token_hashed(
    settings, session_factory, robotfile, clock
) -> None:
    result, envelope = _enroll(session_factory, settings, robotfile, clock.current)
    assert result.status == "accepted"
    assert result.device_token
    assert result.descriptor_id is not None
    assert result.reply_topic == "dm/v1/enroll/esp32-a1b2c3d4e5f6/reply"
    assert result.heartbeat_interval_s == 30

    with session_factory() as session:
        device = session.get(Device, result.device_id)
        assert device is not None
        assert device.hardware_uid == "esp32-a1b2c3d4e5f6"
        assert device.status == "active"
        assert device.hardware == "esp32"
        assert device.firmware_version == "1.0.0"
        assert device.active_descriptor_id == result.descriptor_id
        assert device.name == "Greenhouse thermostat"

        descriptor = session.get(RobotFileVersion, result.descriptor_id)
        assert descriptor is not None
        assert descriptor.version == 1
        assert descriptor.content_hash == robotfile.content_hash
        assert descriptor.parsed == robotfile.canonical

        credential = session.get(DeviceCredential, result.device_id)
        assert credential is not None
        assert credential.token_hash == hashlib.sha256(result.device_token.encode()).hexdigest()
        assert credential.token_hash != result.device_token
        assert credential.rotated_at is None
        assert verify_device_token(session, result.device_id, result.device_token) is True
        assert verify_device_token(session, result.device_id, "wrong-token") is False

        state = session.get(DeviceState, result.device_id)
        assert state is not None
        assert state.online is False
        assert state.last_seen_at is None
        assert state.last_heartbeat_at is None

        messages = session.scalars(select(Message)).all()
        assert len(messages) == 1
        assert messages[0].message_id == envelope.message_id
        assert messages[0].device_id == result.device_id
        assert messages[0].outcome == "ok"
        assert messages[0].kind == "enroll"
        assert result.device_token not in (messages[0].payload or {}).values()
        assert result.device_token not in descriptor.raw_yaml


def test_invalid_enroll_creates_no_device_and_is_deduplicated(
    settings, session_factory, robotfile, clock
) -> None:
    broken = _modified(robotfile, name="INVALID NAME")
    envelope = _envelope(
        "dm/v1/enroll",
        enroll_envelope("esp32-invalid-0001", broken, message_id=str(uuid.uuid4())),
    )
    with session_factory() as session:
        result = enroll(session, envelope, settings, now=clock.current)
    assert result.status == "rejected"
    assert result.error is not None
    assert result.error["code"] == "invalid_robotfile"
    assert result.error["path"] == "name"

    with session_factory() as session:
        assert _count(session, Device) == 0
        assert _count(session, RobotFileVersion) == 0
        assert _count(session, DeviceCredential) == 0
        assert _count(session, DeviceState) == 0
        messages = session.scalars(select(Message)).all()
        assert len(messages) == 1
        assert messages[0].device_id is None
        assert messages[0].outcome == "rejected"
        assert "invalid_robotfile" in (messages[0].error or "")

    # Same message_id delivered again: no duplicate message row, same rejection error.
    with session_factory() as session:
        duplicate = enroll(session, envelope, settings, now=clock.current)
    assert duplicate.status == "rejected"
    assert duplicate.outcome == "duplicate"
    assert duplicate.error == result.error
    with session_factory() as session:
        assert _count(session, Message) == 1
        assert _count(session, Device) == 0


def test_already_enrolled_new_message_does_not_issue_new_token(
    settings, session_factory, robotfile, clock
) -> None:
    first, _ = _enroll(session_factory, settings, robotfile, clock.current)
    with session_factory() as session:
        original_hash = session.get(DeviceCredential, first.device_id).token_hash

    second_envelope = _envelope(
        "dm/v1/enroll",
        enroll_envelope("esp32-a1b2c3d4e5f6", robotfile.canonical),
    )
    with session_factory() as session:
        second = enroll(session, second_envelope, settings, now=clock.current)
    assert second.status == "rejected"
    assert second.error and second.error["code"] == "already_enrolled"
    assert second.device_token is None
    with session_factory() as session:
        assert _count(session, Device) == 1
        assert _count(session, RobotFileVersion) == 1
        assert session.get(DeviceCredential, first.device_id).token_hash == original_hash
        outcomes = [row.outcome for row in session.scalars(select(Message)).all()]
        assert sorted(outcomes) == ["ok", "rejected"]


def test_duplicate_enroll_message_id_is_processed_once(
    settings, session_factory, robotfile, clock
) -> None:
    message_id = str(uuid.uuid4())
    first, envelope = _enroll(
        session_factory, settings, robotfile, clock.current, message_id=message_id
    )
    assert first.status == "accepted"
    with session_factory() as session:
        original_token_hash = session.get(DeviceCredential, first.device_id).token_hash

    with session_factory() as session:
        duplicate = enroll(session, envelope, settings, now=clock.current)
    assert duplicate.status == "duplicate"
    assert duplicate.outcome == "duplicate"
    assert duplicate.error and duplicate.error["code"] == "already_enrolled"
    assert duplicate.device_token is None
    with session_factory() as session:
        assert _count(session, Device) == 1
        assert _count(session, RobotFileVersion) == 1
        assert _count(session, DeviceCredential) == 1
        assert _count(session, Message) == 1
        assert session.get(DeviceCredential, first.device_id).token_hash == original_token_hash


def test_heartbeat_updates_contact_and_is_idempotent(
    settings, session_factory, robotfile, clock
) -> None:
    enrolled, _ = _enroll(session_factory, settings, robotfile, clock.current)
    clock.advance(5)
    heartbeat_message_id = str(uuid.uuid4())
    envelope = _envelope(
        f"dm/v1/{enrolled.device_id}/up/heartbeat",
        heartbeat_envelope(enrolled.device_id, message_id=heartbeat_message_id),
    )
    with session_factory() as session:
        result = heartbeat(session, envelope, settings, now=clock.current)
    assert result.status == "accepted"
    with session_factory() as session:
        state = session.get(DeviceState, enrolled.device_id)
        device = session.get(Device, enrolled.device_id)
        assert state.online is True
        assert state.last_seen_at == clock.current
        assert state.last_heartbeat_at == clock.current
        assert device.last_seen_at == clock.current
        assert _count(session, Message) == 2  # enroll + heartbeat

    with session_factory() as session:
        duplicate = heartbeat(session, envelope, settings, now=clock.current)
    assert duplicate.status == "duplicate"
    with session_factory() as session:
        assert _count(session, Message) == 2


def test_unknown_device_heartbeat_and_register_are_rejected(
    settings, session_factory, robotfile, clock
) -> None:
    unknown_id = uuid.uuid4()
    heartbeat_env = _envelope(
        f"dm/v1/{unknown_id}/up/heartbeat",
        heartbeat_envelope(unknown_id),
    )
    with session_factory() as session:
        result = heartbeat(session, heartbeat_env, settings, now=clock.current)
    assert result.status == "rejected"
    assert result.error and result.error["code"] == "unauthorized"

    register_env = _envelope(
        f"dm/v1/{unknown_id}/up/register",
        register_envelope(unknown_id, robotfile.canonical),
    )
    with session_factory() as session:
        result = register_device(session, register_env, settings, now=clock.current)
    assert result.status == "rejected"
    assert result.error and result.error["code"] == "unauthorized"
    with session_factory() as session:
        assert _count(session, Device) == 0


def test_register_new_version_same_hash_downgrade_and_invalid(
    settings, session_factory, robotfile, clock, caplog
) -> None:
    enrolled, _ = _enroll(session_factory, settings, robotfile, clock.current)

    # New content hash -> immutable version 2 and active pointer update.
    updated = _modified(
        robotfile,
        firmware_version="1.1.0",
        heartbeat_interval_s=45,
    )
    clock.advance(1)
    env = _envelope(
        f"dm/v1/{enrolled.device_id}/up/register",
        register_envelope(enrolled.device_id, updated),
    )
    with session_factory() as session:
        result = register_device(session, env, settings, now=clock.current)
    assert result.status == "accepted"
    assert result.created_new_descriptor is True
    assert result.descriptor_id != enrolled.descriptor_id
    with session_factory() as session:
        device = session.get(Device, enrolled.device_id)
        assert device.firmware_version == "1.1.0"
        assert device.active_descriptor_id == result.descriptor_id
        descriptors = session.scalars(
            select(RobotFileVersion).order_by(RobotFileVersion.version)
        ).all()
        assert [d.version for d in descriptors] == [1, 2]
        assert descriptors[1].content_hash != descriptors[0].content_hash
        assert descriptors[0].parsed["firmware_version"] == "1.0.0"
        assert descriptors[1].parsed["firmware_version"] == "1.1.0"

    # Same hash -> no new descriptor row.
    same_env = _envelope(
        f"dm/v1/{enrolled.device_id}/up/register",
        register_envelope(enrolled.device_id, updated),
    )
    with session_factory() as session:
        same = register_device(session, same_env, settings, now=clock.current)
    assert same.status == "accepted"
    assert same.created_new_descriptor is False
    assert same.descriptor_id == result.descriptor_id
    with session_factory() as session:
        assert _count(session, RobotFileVersion) == 2

    # Firmware downgrade is accepted and logged as a warning.
    downgraded = _modified(
        robotfile,
        firmware_version="0.9.0",
        heartbeat_interval_s=20,
    )
    caplog.set_level("WARNING", logger="app.registry.service")
    downgrade_env = _envelope(
        f"dm/v1/{enrolled.device_id}/up/register",
        register_envelope(enrolled.device_id, downgraded),
    )
    with session_factory() as session:
        downgrade = register_device(session, downgrade_env, settings, now=clock.current)
    assert downgrade.status == "accepted"
    assert downgrade.created_new_descriptor is True
    assert any(getattr(record, "event", None) == "firmware_downgrade" for record in caplog.records)

    # Invalid descriptor is rejected and creates no version or state/contact mutation.
    with session_factory() as session:
        last_seen_before_invalid = session.get(Device, enrolled.device_id).last_seen_at
    clock.advance(2)
    invalid = _modified(robotfile, commands=[{"name": "bad", "timeout_s": 999, "params": []}])
    invalid_env = _envelope(
        f"dm/v1/{enrolled.device_id}/up/register",
        register_envelope(enrolled.device_id, invalid),
    )
    with session_factory() as session:
        rejected = register_device(session, invalid_env, settings, now=clock.current)
    assert rejected.status == "rejected"
    assert rejected.error and rejected.error["path"] == "commands[0].timeout_s"
    with session_factory() as session:
        assert _count(session, RobotFileVersion) == 3
        device = session.get(Device, enrolled.device_id)
        assert device.active_descriptor_id == downgrade.descriptor_id
        assert device.last_seen_at == last_seen_before_invalid
        assert device.last_seen_at != clock.current


def test_disabled_device_is_rejected_and_never_online(
    settings, session_factory, robotfile, clock
) -> None:
    enrolled, _ = _enroll(session_factory, settings, robotfile, clock.current)
    with session_factory() as session:
        device = session.get(Device, enrolled.device_id)
        device.status = "disabled"
        session.commit()

    heartbeat_env = _envelope(
        f"dm/v1/{enrolled.device_id}/up/heartbeat",
        heartbeat_envelope(enrolled.device_id),
    )
    with session_factory() as session:
        result = heartbeat(session, heartbeat_env, settings, now=clock.current)
    assert result.status == "rejected"
    assert result.error and result.error["code"] == "device_disabled"
    with session_factory() as session:
        state = session.get(DeviceState, enrolled.device_id)
        assert state.online is False
        assert state.last_seen_at is None
