"""Lazy enrollment, re-registration and descriptor versioning."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.catalog.service import robotfile_compatibility_error
from app.clock import ensure_utc, utcnow
from app.config import Settings
from app.descriptor import RobotFileError, parse_robotfile
from app.descriptor.models import RobotFile
from app.identity import sanitize_principal
from app.logging import get_logger
from app.messaging.envelope import Envelope
from app.mqtt_monitor import record_mqtt_event
from app.persistence.models import (
    Device,
    DeviceCredential,
    DeviceState,
    Message,
    RobotFileVersion,
)
from app.registry.tokens import generate_device_token, hash_device_token, verify_device_token
from app.state.service import touch_contact

logger = get_logger(__name__)

_SEMVER_CORE_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)


@dataclass
class EnrollmentResult:
    status: str  # accepted | rejected | duplicate
    outcome: str  # ok | rejected | duplicate
    error: dict[str, Any] | None = None
    device_id: uuid.UUID | None = None
    descriptor_id: uuid.UUID | None = None
    device_token: str | None = None
    heartbeat_interval_s: int | None = None
    hardware_uid: str | None = None
    reply_topic: str | None = None


@dataclass
class RegistrationResult:
    status: str  # accepted | rejected | duplicate
    outcome: str
    error: dict[str, Any] | None = None
    device_id: uuid.UUID | None = None
    descriptor_id: uuid.UUID | None = None
    created_new_descriptor: bool = False
    reply_topic: str | None = None


@dataclass
class HeartbeatResult:
    status: str  # accepted | rejected | duplicate
    outcome: str
    error: dict[str, Any] | None = None
    device_id: uuid.UUID | None = None


def _error_detail(code: str, message: str, path: str = "$") -> dict[str, Any]:
    return {"code": code, "message": message, "path": path}


def _store_error(detail: dict[str, Any]) -> str:
    return json.dumps(detail, sort_keys=True, separators=(",", ":"))


def _load_error(text: str | None) -> dict[str, Any]:
    if not text:
        return _error_detail("invalid_payload", "Message rejected", "$")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    return _error_detail("invalid_payload", text, "$")


def _parse_semver(version: str) -> tuple[int, int, int, tuple[str, ...]] | None:
    match = _SEMVER_CORE_RE.match(version)
    if not match:
        return None
    pre = tuple(match.group(4).split(".")) if match.group(4) else ()
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), pre


def is_firmware_downgrade(old_version: str, new_version: str) -> bool:
    old = _parse_semver(old_version)
    new = _parse_semver(new_version)
    if old is None or new is None:
        return False
    old_core, old_pre = old[:3], old[3]
    new_core, new_pre = new[:3], new[3]
    if new_core != old_core:
        return new_core < old_core
    if not old_pre and not new_pre:
        return False
    if old_pre and not new_pre:
        return False
    if not old_pre and new_pre:
        return True
    # Both have pre-release identifiers; compare per SemVer rules.
    for old_part, new_part in zip(old_pre, new_pre, strict=False):
        if old_part == new_part:
            continue
        old_num = old_part.isdigit()
        new_num = new_part.isdigit()
        if old_num and new_num:
            return int(new_part) < int(old_part)
        if old_num != new_num:
            return old_num  # numeric identifiers have lower precedence
        return new_part < old_part
    return len(new_pre) < len(old_pre)


def _dedupe_key_for_device(device_id: uuid.UUID, message_id: uuid.UUID) -> str:
    return f"{device_id}:{message_id}"


def _find_message(session: Session, dedupe_key: str) -> Message | None:
    return session.scalar(select(Message).where(Message.dedupe_key == dedupe_key))


def _device_by_hardware_uid(session: Session, hardware_uid: str) -> Device | None:
    return session.scalar(select(Device).where(Device.hardware_uid == hardware_uid))


def _unauthorized_token_error() -> dict[str, Any]:
    return _error_detail("unauthorized", "Invalid or missing device token", "device_token")


def authenticate_device(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    trusted: bool = False,
) -> dict[str, Any] | None:
    """Verify the per-device bearer token when enforcement is enabled.

    ``trusted`` is reserved for server-side simulator endpoints which have
    already authorized the virtual device through the operator console; the
    MQTT/RabbitMQ ingest path never sets it.
    """
    if trusted or not settings.require_device_token:
        return None
    if envelope.device_id is None or not envelope.device_token:
        return _unauthorized_token_error()
    if not verify_device_token(session, envelope.device_id, envelope.device_token):
        return _unauthorized_token_error()
    return None


def _parse_descriptor(envelope: Envelope, settings: Settings) -> RobotFile:
    robotfile_input = envelope.payload.get("robotfile")
    return parse_robotfile(robotfile_input, max_bytes=settings.max_robotfile_bytes)


def _sanitized_payload(envelope: Envelope) -> dict[str, Any]:
    """Rejected messages never persist the full RobotFile body."""
    payload = dict(envelope.payload)
    if "robotfile" in payload:
        payload.pop("robotfile")
        payload["robotfile_omitted"] = True
    return payload


def _record_rejected(
    session: Session,
    *,
    device_id: uuid.UUID | None,
    dedupe_key: str,
    envelope: Envelope,
    now: datetime,
    error: dict[str, Any],
) -> Message:
    record = Message(
        device_id=device_id,
        message_id=envelope.message_id,
        dedupe_key=dedupe_key,
        kind=envelope.type,
        channel=envelope.channel,
        topic=envelope.topic,
        payload=_sanitized_payload(envelope),
        received_at=now,
        outcome="rejected",
        error=_store_error(error),
    )
    session.add(record)
    record_mqtt_event(
        session,
        device_id=device_id,
        direction="in",
        topic=envelope.topic,
        kind=envelope.type,
        channel=envelope.channel,
        payload=_sanitized_payload(envelope),
        outcome="rejected",
        error=error,
        message_id=envelope.message_id,
        recorded_at=now,
    )
    return record


def _record_ok(
    session: Session,
    *,
    device_id: uuid.UUID | None,
    dedupe_key: str,
    envelope: Envelope,
    now: datetime,
) -> Message:
    record = Message(
        device_id=device_id,
        message_id=envelope.message_id,
        dedupe_key=dedupe_key,
        kind=envelope.type,
        channel=envelope.channel,
        topic=envelope.topic,
        payload=envelope.payload,
        received_at=now,
        outcome="ok",
        error=None,
    )
    session.add(record)
    record_mqtt_event(
        session,
        device_id=device_id,
        direction="in",
        topic=envelope.topic,
        kind=envelope.type,
        channel=envelope.channel,
        payload=envelope.payload,
        outcome="ok",
        message_id=envelope.message_id,
        recorded_at=now,
    )
    return record


def enroll(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime | None = None,
    commit: bool = True,
    is_virtual: bool = False,
) -> EnrollmentResult:
    """Handle an enroll message atomically; returns a result for the reply publisher.

    Internal callers may pass ``commit=False`` (and ``is_virtual=True``) to
    include enrollment rows in an outer transaction, such as simulator
    promotion, which commits the device and its simulator extension together.
    """
    current = ensure_utc(now or utcnow())

    def finish() -> None:
        if commit:
            session.commit()
        else:
            session.flush()

    assert current is not None
    hardware_uid: str = envelope.payload["hardware_uid"]
    dedupe_key = f"enroll:{envelope.message_id}"
    reply_topic = f"dm/v1/enroll/{hardware_uid}/reply"

    def already_enrolled_error() -> dict[str, Any]:
        return _error_detail(
            "already_enrolled",
            "This hardware_uid is already enrolled; a new token is not issued.",
            "payload.hardware_uid",
        )

    # A delivery of the same enrollment message is processed at most once.
    existing_message = _find_message(session, dedupe_key)
    if existing_message is not None:
        existing_device_id = existing_message.device_id
        session.rollback()
        if existing_device_id is not None:
            return EnrollmentResult(
                status="duplicate",
                outcome="duplicate",
                error=already_enrolled_error(),
                device_id=existing_device_id,
                hardware_uid=hardware_uid,
                reply_topic=reply_topic,
            )
        try:
            _parse_descriptor(envelope, settings)
        except RobotFileError as exc:
            return EnrollmentResult(
                status="rejected",
                outcome="duplicate",
                error=exc.to_dict(),
                hardware_uid=hardware_uid,
                reply_topic=reply_topic,
            )
        return EnrollmentResult(
            status="duplicate",
            outcome="duplicate",
            error=_error_detail("invalid_payload", "Duplicate enrollment message", "$"),
            hardware_uid=hardware_uid,
            reply_topic=reply_topic,
        )

    existing_device = _device_by_hardware_uid(session, hardware_uid)
    if existing_device is not None:
        error = already_enrolled_error()
        _record_rejected(
            session,
            device_id=existing_device.id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=error,
        )
        finish()
        logger.info(
            "enrollment rejected: already enrolled",
            extra={
                "event": "enrollment_already_enrolled",
                "message_id": str(envelope.message_id),
                "device_id": str(existing_device.id),
                "hardware_uid": hardware_uid,
            },
        )
        return EnrollmentResult(
            status="rejected",
            outcome="rejected",
            error=error,
            device_id=existing_device.id,
            hardware_uid=hardware_uid,
            reply_topic=reply_topic,
        )

    try:
        robotfile = _parse_descriptor(envelope, settings)
    except RobotFileError as exc:
        error = exc.to_dict()
        _record_rejected(
            session,
            device_id=None,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=error,
        )
        finish()
        logger.info(
            "enrollment rejected: invalid RobotFile",
            extra={
                "event": "enrollment_rejected",
                "message_id": str(envelope.message_id),
                "hardware_uid": hardware_uid,
                "error_code": error.get("code"),
                "error_path": error.get("path"),
            },
        )
        return EnrollmentResult(
            status="rejected",
            outcome="rejected",
            error=error,
            hardware_uid=hardware_uid,
            reply_topic=reply_topic,
        )

    compatibility_error = robotfile_compatibility_error(session, robotfile)
    if compatibility_error is not None:
        _record_rejected(
            session,
            device_id=None,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=compatibility_error,
        )
        finish()
        logger.info(
            "enrollment rejected: hardware/firmware not compatible",
            extra={
                "event": "enrollment_rejected",
                "message_id": str(envelope.message_id),
                "hardware_uid": hardware_uid,
                "error_code": compatibility_error.get("code"),
                "error_path": compatibility_error.get("path"),
            },
        )
        return EnrollmentResult(
            status="rejected",
            outcome="rejected",
            error=compatibility_error,
            hardware_uid=hardware_uid,
            reply_topic=reply_topic,
        )

    device_id = uuid.uuid4()
    descriptor_id = uuid.uuid4()
    token = generate_device_token(settings.token_bytes)
    payload_name = envelope.payload.get("name")
    device_name = payload_name or robotfile.name

    try:
        device = Device(
            id=device_id,
            hardware_uid=hardware_uid,
            name=device_name,
            hardware=robotfile.hardware,
            firmware_version=robotfile.firmware_version,
            status="active",
            active_descriptor_id=descriptor_id,
            enrolled_at=current,
            compatibility_disabled=False,
            is_virtual=is_virtual,
            last_seen_at=None,
            created_at=current,
            updated_at=current,
        )
        session.add(device)
        session.flush()

        descriptor = RobotFileVersion(
            id=descriptor_id,
            device_id=device_id,
            version=1,
            schema_version=robotfile.schema_version,
            hardware=robotfile.hardware,
            firmware_version=robotfile.firmware_version,
            content_hash=robotfile.content_hash,
            parsed=robotfile.canonical,
            raw_yaml=robotfile.raw_source,
            created_at=current,
        )
        session.add(descriptor)
        session.add(
            DeviceCredential(
                device_id=device_id,
                token_hash=hash_device_token(token),
                created_at=current,
            )
        )
        session.add(
            DeviceState(
                device_id=device_id,
                online=False,
                last_seen_at=None,
                last_heartbeat_at=None,
                updated_at=current,
            )
        )
        _record_ok(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
        )
        finish()
    except IntegrityError:
        session.rollback()
        # A concurrent enroll/duplicate won the race.
        existing_message = _find_message(session, dedupe_key)
        existing_device = _device_by_hardware_uid(session, hardware_uid)
        if existing_message is not None and existing_message.device_id is not None:
            return EnrollmentResult(
                status="duplicate",
                outcome="duplicate",
                error=already_enrolled_error(),
                device_id=existing_message.device_id,
                hardware_uid=hardware_uid,
                reply_topic=reply_topic,
            )
        return EnrollmentResult(
            status="rejected",
            outcome="rejected",
            error=already_enrolled_error()
            if existing_device is not None
            else _error_detail("invalid_payload", "Enrollment conflict", "$"),
            device_id=existing_device.id if existing_device else None,
            hardware_uid=hardware_uid,
            reply_topic=reply_topic,
        )

    logger.info(
        "device enrolled",
        extra={
            "event": "device_enrolled",
            "message_id": str(envelope.message_id),
            "device_id": str(device_id),
            "hardware_uid": hardware_uid,
            "hardware": robotfile.hardware,
            "firmware_version": robotfile.firmware_version,
            "descriptor_id": str(descriptor_id),
        },
    )
    return EnrollmentResult(
        status="accepted",
        outcome="ok",
        device_id=device_id,
        descriptor_id=descriptor_id,
        device_token=token,
        heartbeat_interval_s=robotfile.heartbeat_interval_s,
        hardware_uid=hardware_uid,
        reply_topic=reply_topic,
    )


def register_device(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime | None = None,
    trusted: bool = False,
) -> RegistrationResult:
    """Handle register (descriptor update) with immutable versioned hashes."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    device_id = envelope.device_id
    assert device_id is not None
    reply_topic = f"dm/v1/{device_id}/down/register-ack"
    dedupe_key = _dedupe_key_for_device(device_id, envelope.message_id)

    existing_message = _find_message(session, dedupe_key)
    if existing_message is not None:
        previous_outcome = existing_message.outcome
        previous_error = existing_message.error
        session.rollback()
        if previous_outcome == "ok":
            device = session.get(Device, device_id)
            return RegistrationResult(
                status="accepted",
                outcome="duplicate",
                device_id=device_id,
                descriptor_id=device.active_descriptor_id if device else None,
                reply_topic=reply_topic,
            )
        return RegistrationResult(
            status="rejected",
            outcome="duplicate",
            device_id=device_id,
            error=_load_error(previous_error),
            reply_topic=reply_topic,
        )

    device = session.get(Device, device_id)
    if device is None:
        error = _error_detail("unauthorized", "Unknown device", "device_id")
        session.rollback()
        record_mqtt_event(
            session,
            device_id=None,
            direction="in",
            topic=envelope.topic,
            kind=envelope.type,
            channel=envelope.channel,
            payload=envelope.payload,
            outcome="rejected",
            error=error,
            message_id=envelope.message_id,
            recorded_at=current,
        )
        session.commit()
        logger.warning(
            "registration rejected: unknown device",
            extra={
                "event": "registration_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
            },
        )
        return RegistrationResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=error,
            reply_topic=reply_topic,
        )

    auth_error = authenticate_device(session, envelope, settings, trusted=trusted)
    if auth_error is not None:
        _record_rejected(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=auth_error,
        )
        session.commit()
        logger.info(
            "registration rejected: unauthorized device token",
            extra={
                "event": "registration_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "error_code": "unauthorized",
            },
        )
        return RegistrationResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=auth_error,
            reply_topic=reply_topic,
        )

    state = session.get(DeviceState, device_id)
    if device.status == "disabled":
        error = _error_detail("device_disabled", "Device is disabled", "device_id")
        _record_rejected(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=error,
        )
        session.commit()
        return RegistrationResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=error,
            reply_topic=reply_topic,
        )

    try:
        robotfile = _parse_descriptor(envelope, settings)
    except RobotFileError as exc:
        error = exc.to_dict()
        _record_rejected(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=error,
        )
        session.commit()
        logger.info(
            "registration rejected: invalid RobotFile",
            extra={
                "event": "registration_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "error_code": error.get("code"),
                "error_path": error.get("path"),
            },
        )
        return RegistrationResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=error,
            reply_topic=reply_topic,
        )

    compatibility_error = robotfile_compatibility_error(session, robotfile)
    if compatibility_error is not None:
        _record_rejected(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=compatibility_error,
        )
        session.commit()
        logger.info(
            "registration rejected: hardware/firmware not compatible",
            extra={
                "event": "registration_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "error_code": compatibility_error.get("code"),
                "error_path": compatibility_error.get("path"),
            },
        )
        return RegistrationResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=compatibility_error,
            reply_topic=reply_topic,
        )

    active = (
        session.get(RobotFileVersion, device.active_descriptor_id)
        if device.active_descriptor_id
        else None
    )
    previous_firmware = device.firmware_version
    if is_firmware_downgrade(previous_firmware, robotfile.firmware_version):
        logger.warning(
            "firmware downgrade accepted",
            extra={
                "event": "firmware_downgrade",
                "device_id": str(device_id),
                "from_version": previous_firmware,
                "to_version": robotfile.firmware_version,
            },
        )

    if active is not None and active.content_hash == robotfile.content_hash:
        # Idempotent metadata refresh: no new descriptor row.
        device.firmware_version = robotfile.firmware_version
        device.hardware = robotfile.hardware
        if envelope.payload.get("name"):
            device.name = envelope.payload["name"]
        touch_contact(session, device, state, settings=settings, now=current)
        _record_ok(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
        )
        session.commit()
        logger.info(
            "registration refreshed existing descriptor",
            extra={
                "event": "registration_idempotent",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "descriptor_id": str(active.id),
                "content_hash": robotfile.content_hash,
            },
        )
        return RegistrationResult(
            status="accepted",
            outcome="ok",
            device_id=device_id,
            descriptor_id=active.id,
            created_new_descriptor=False,
            reply_topic=reply_topic,
        )

    next_version = (
        int(
            session.scalar(
                select(func.coalesce(func.max(RobotFileVersion.version), 0)).where(
                    RobotFileVersion.device_id == device_id
                )
            )
            or 0
        )
        + 1
    )
    descriptor_id = uuid.uuid4()
    new_descriptor = RobotFileVersion(
        id=descriptor_id,
        device_id=device_id,
        version=next_version,
        schema_version=robotfile.schema_version,
        hardware=robotfile.hardware,
        firmware_version=robotfile.firmware_version,
        content_hash=robotfile.content_hash,
        parsed=robotfile.canonical,
        raw_yaml=robotfile.raw_source,
        created_at=current,
    )
    session.add(new_descriptor)
    device.active_descriptor_id = descriptor_id
    device.firmware_version = robotfile.firmware_version
    device.hardware = robotfile.hardware
    if envelope.payload.get("name"):
        device.name = envelope.payload["name"]
    device.updated_at = current
    touch_contact(session, device, state, settings=settings, now=current)
    _record_ok(
        session,
        device_id=device_id,
        dedupe_key=dedupe_key,
        envelope=envelope,
        now=current,
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = _find_message(session, dedupe_key)
        if existing is not None and existing.outcome == "ok":
            current_device = session.get(Device, device_id)
            return RegistrationResult(
                status="accepted",
                outcome="duplicate",
                device_id=device_id,
                descriptor_id=current_device.active_descriptor_id if current_device else None,
                reply_topic=reply_topic,
            )
        raise

    logger.info(
        "descriptor version stored",
        extra={
            "event": "descriptor_versioned",
            "message_id": str(envelope.message_id),
            "device_id": str(device_id),
            "descriptor_id": str(descriptor_id),
            "descriptor_version": next_version,
            "content_hash": robotfile.content_hash,
        },
    )
    return RegistrationResult(
        status="accepted",
        outcome="ok",
        device_id=device_id,
        descriptor_id=descriptor_id,
        created_new_descriptor=True,
        reply_topic=reply_topic,
    )


def heartbeat(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime | None = None,
    trusted: bool = False,
    commit: bool = True,
) -> HeartbeatResult:
    """Handle a heartbeat: update last contact and online state."""
    current = ensure_utc(now or utcnow())

    def finish() -> None:
        if commit:
            session.commit()
        else:
            session.flush()

    assert current is not None
    device_id = envelope.device_id
    assert device_id is not None
    dedupe_key = _dedupe_key_for_device(device_id, envelope.message_id)

    existing_message = _find_message(session, dedupe_key)
    if existing_message is not None:
        previous_outcome = existing_message.outcome
        previous_error = existing_message.error
        session.rollback()
        return HeartbeatResult(
            status="duplicate",
            outcome="duplicate",
            device_id=device_id,
            error=_load_error(previous_error) if previous_outcome != "ok" else None,
        )

    device = session.get(Device, device_id)
    if device is None:
        error = _error_detail("unauthorized", "Unknown device", "device_id")
        session.rollback()
        record_mqtt_event(
            session,
            device_id=None,
            direction="in",
            topic=envelope.topic,
            kind=envelope.type,
            channel=envelope.channel,
            payload=envelope.payload,
            outcome="rejected",
            error=error,
            message_id=envelope.message_id,
            recorded_at=current,
        )
        session.commit()
        logger.warning(
            "heartbeat rejected: unknown device",
            extra={
                "event": "heartbeat_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
            },
        )
        return HeartbeatResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=error,
        )

    auth_error = authenticate_device(session, envelope, settings, trusted=trusted)
    if auth_error is not None:
        _record_rejected(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=auth_error,
        )
        finish()
        return HeartbeatResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=auth_error,
        )

    if device.status == "disabled":
        error = _error_detail("device_disabled", "Device is disabled", "device_id")
        _record_rejected(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            error=error,
        )
        finish()
        return HeartbeatResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            error=error,
        )

    state = session.get(DeviceState, device_id)
    touch_contact(session, device, state, settings=settings, now=current, heartbeat=True)
    _record_ok(
        session,
        device_id=device_id,
        dedupe_key=dedupe_key,
        envelope=envelope,
        now=current,
    )
    finish()
    return HeartbeatResult(status="accepted", outcome="ok", device_id=device_id)


@dataclass
class TokenRotationResult:
    device_id: uuid.UUID
    device_token: str
    rotated_at: datetime


def rotate_device_token(
    session: Session,
    device_id: uuid.UUID,
    settings: Settings,
    *,
    now: datetime | None = None,
    actor: str | None = None,
) -> TokenRotationResult:
    """Rotate a device bearer token; old token becomes invalid immediately."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    device = session.get(Device, device_id)
    if device is None:
        raise LookupError(f"Device {device_id} not found")
    token = generate_device_token(settings.token_bytes)
    credential = session.get(DeviceCredential, device_id)
    if credential is None:
        credential = DeviceCredential(
            device_id=device_id,
            token_hash=hash_device_token(token),
            created_at=current,
            rotated_at=current,
        )
        session.add(credential)
    else:
        credential.token_hash = hash_device_token(token)
        credential.rotated_at = current
    session.commit()
    logger.info(
        "device token rotated",
        extra={
            "event": "device_token_rotated",
            "device_id": str(device_id),
            "hardware_uid": device.hardware_uid,
            "actor": sanitize_principal(actor),
        },
    )
    return TokenRotationResult(device_id=device_id, device_token=token, rotated_at=current)
