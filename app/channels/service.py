"""Channel data ingestion validated against the active RobotFile descriptor."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.channels.validation import validate_fields
from app.clock import ensure_utc, utcnow
from app.config import Settings
from app.descriptor import RobotFileError, parse_robotfile
from app.logging import get_logger
from app.messaging.envelope import Envelope
from app.mqtt_monitor import record_mqtt_event
from app.persistence.models import Device, DeviceState, Message, RobotFileVersion
from app.registry.service import authenticate_device
from app.state.service import touch_contact

logger = get_logger(__name__)


@dataclass
class ChannelIngestResult:
    status: str  # accepted | rejected | duplicate
    outcome: str  # ok | rejected | duplicate
    device_id: uuid.UUID | None = None
    channel: str | None = None
    error: dict[str, Any] | None = None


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


def _dedupe_key(device_id: uuid.UUID, message_id: uuid.UUID) -> str:
    return f"{device_id}:{message_id}"


def _find_message(session: Session, dedupe_key: str) -> Message | None:
    return session.scalar(select(Message).where(Message.dedupe_key == dedupe_key))


def _record_message(
    session: Session,
    *,
    device_id: uuid.UUID,
    dedupe_key: str,
    envelope: Envelope,
    now: datetime,
    outcome: str,
    error: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> Message:
    event_payload = payload if payload is not None else envelope.payload
    record = Message(
        device_id=device_id,
        message_id=envelope.message_id,
        dedupe_key=dedupe_key,
        kind=envelope.type,
        channel=envelope.channel,
        topic=envelope.topic,
        payload=event_payload,
        received_at=now,
        outcome=outcome,
        error=_store_error(error) if error is not None else None,
    )
    session.add(record)
    record_mqtt_event(
        session,
        device_id=device_id,
        direction="in",
        topic=envelope.topic,
        kind=envelope.type,
        channel=envelope.channel,
        payload=event_payload,
        outcome=outcome,
        error=error,
        message_id=envelope.message_id,
        recorded_at=now,
    )
    return record


def ingest_channel_data(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime | None = None,
    trusted: bool = False,
) -> ChannelIngestResult:
    """Validate and persist one channel_data uplink.

    Accepted rows are linked to the device and refresh contact. Invalid rows
    (undeclared channel, field errors, disabled device) are stored as
    ``rejected`` with a structured error and never update contact or count as
    valid traffic. Duplicate ``message_id`` deliveries are no-ops.
    """
    current = ensure_utc(now or utcnow())
    assert current is not None
    device_id = envelope.device_id
    assert device_id is not None
    channel_name = envelope.channel
    dedupe_key = _dedupe_key(device_id, envelope.message_id)

    existing = _find_message(session, dedupe_key)
    if existing is not None:
        previous_outcome = existing.outcome
        previous_error = existing.error
        session.rollback()
        return ChannelIngestResult(
            status="duplicate",
            outcome="duplicate",
            device_id=device_id,
            channel=channel_name,
            error=_load_error(previous_error) if previous_outcome != "ok" else None,
        )

    device = session.get(Device, device_id)
    if device is None:
        session.rollback()
        error = _error_detail("unauthorized", "Unknown device", "device_id")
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
            "channel data rejected: unknown device",
            extra={
                "event": "channel_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "channel": channel_name,
                "error_code": "unauthorized",
            },
        )
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=error,
        )

    auth_error = authenticate_device(session, envelope, settings, trusted=trusted)
    if auth_error is not None:
        _record_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=auth_error,
        )
        session.commit()
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=auth_error,
        )

    if device.status == "disabled":
        error = _error_detail("device_disabled", "Device is disabled", "device_id")
        _record_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        logger.info(
            "channel data rejected: device disabled",
            extra={
                "event": "channel_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "channel": channel_name,
                "error_code": "device_disabled",
            },
        )
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=error,
        )

    descriptor = (
        session.get(RobotFileVersion, device.active_descriptor_id)
        if device.active_descriptor_id
        else None
    )
    if descriptor is None:
        error = _error_detail("descriptor_missing", "Device has no active descriptor", "descriptor")
        _record_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=error,
        )

    try:
        robotfile = parse_robotfile(descriptor.parsed, max_bytes=settings.max_robotfile_bytes)
    except RobotFileError as exc:
        error = exc.to_dict()
        _record_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=error,
        )

    channel = robotfile.channel(channel_name or "")
    if channel is None or channel.direction != "uplink":
        error = _error_detail(
            "undeclared_channel",
            f"Channel `{channel_name}` is not declared as an uplink channel",
            "channel",
        )
        _record_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        logger.info(
            "channel data rejected: undeclared channel",
            extra={
                "event": "channel_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "channel": channel_name,
                "error_code": "undeclared_channel",
            },
        )
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=error,
        )

    validated, issues = validate_fields(channel.fields, envelope.payload, path_prefix="payload")
    if issues:
        error = issues[0].to_dict()
        error["errors"] = [issue.to_dict() for issue in issues]
        _record_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        logger.info(
            "channel data rejected: invalid payload",
            extra={
                "event": "channel_rejected",
                "message_id": str(envelope.message_id),
                "device_id": str(device_id),
                "channel": channel_name,
                "error_code": error["code"],
                "error_path": error["path"],
            },
        )
        return ChannelIngestResult(
            status="rejected",
            outcome="rejected",
            device_id=device_id,
            channel=channel_name,
            error=error,
        )

    state = session.get(DeviceState, device_id)
    touch_contact(session, device, state, settings=settings, now=current)
    record = _record_message(
        session,
        device_id=device_id,
        dedupe_key=dedupe_key,
        envelope=envelope,
        now=current,
        outcome="ok",
        payload=validated,
    )
    record.payload = validated
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = _find_message(session, dedupe_key)
        if existing is not None and existing.outcome == "ok":
            return ChannelIngestResult(
                status="duplicate",
                outcome="duplicate",
                device_id=device_id,
                channel=channel_name,
            )
        raise

    logger.info(
        "channel data accepted",
        extra={
            "event": "channel_accepted",
            "message_id": str(envelope.message_id),
            "device_id": str(device_id),
            "channel": channel_name,
        },
    )
    return ChannelIngestResult(
        status="accepted",
        outcome="ok",
        device_id=device_id,
        channel=channel_name,
    )
