"""Command issuance, device command events, timeout sweep and device guard."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.service import device_is_compatible
from app.channels.validation import validate_fields
from app.clock import ensure_utc, iso_utc, utcnow
from app.config import Settings
from app.descriptor import RobotFileError, parse_robotfile
from app.identity import sanitize_principal
from app.logging import get_logger
from app.messaging.envelope import Envelope
from app.mqtt_monitor import record_mqtt_event
from app.persistence.models import Command, Device, DeviceState, Message, RobotFileVersion
from app.registry.service import authenticate_device
from app.state.service import (
    compute_online,
    heartbeat_interval_for,
    touch_contact,
)

logger = get_logger(__name__)

TERMINAL_STATUSES = frozenset({"succeeded", "failed", "timeout"})
NON_TERMINAL_STATUSES = frozenset({"pending", "sent", "acked"})


class CommandError(Exception):
    """Domain/API error carrying an RFC 7807 problem description."""

    def __init__(
        self,
        status_code: int,
        title: str,
        detail: str,
        code: str,
        *,
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.code = code
        self.errors = errors


@dataclass
class CommandEventResult:
    status: str  # accepted | rejected | duplicate
    outcome: str  # ok | rejected | duplicate
    device_id: uuid.UUID | None = None
    command_id: uuid.UUID | None = None
    command_status: str | None = None
    late: bool = False
    error: dict[str, Any] | None = None


@dataclass
class CommandTimeoutResult:
    timed_out: list[uuid.UUID]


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


def _record_event_message(
    session: Session,
    *,
    device_id: uuid.UUID,
    dedupe_key: str,
    envelope: Envelope,
    now: datetime,
    outcome: str,
    error: dict[str, Any] | None = None,
) -> Message:
    record = Message(
        device_id=device_id,
        message_id=envelope.message_id,
        dedupe_key=dedupe_key,
        kind=envelope.type,
        channel=None,
        topic=envelope.topic,
        payload=envelope.payload,
        received_at=now,
        outcome=outcome,
        error=_store_error(error) if error is not None else None,
    )
    session.add(record)
    raw_command_id = envelope.payload.get("command_id")
    command_id = (
        str(raw_command_id)[:64] if isinstance(raw_command_id, str) and raw_command_id else None
    )
    record_mqtt_event(
        session,
        device_id=device_id,
        direction="in",
        topic=envelope.topic,
        kind=envelope.type,
        channel=None,
        payload=envelope.payload,
        outcome=outcome,
        error=error,
        message_id=envelope.message_id,
        command_id=command_id,
        recorded_at=now,
    )
    return record


def _active_robotfile(
    session: Session,
    device: Device,
    settings: Settings,
):
    descriptor = (
        session.get(RobotFileVersion, device.active_descriptor_id)
        if device.active_descriptor_id
        else None
    )
    if descriptor is None:
        raise CommandError(
            409,
            "No active descriptor",
            "Device has no active RobotFile descriptor.",
            "descriptor_missing",
        )
    try:
        robotfile = parse_robotfile(descriptor.parsed, max_bytes=settings.max_robotfile_bytes)
    except RobotFileError as exc:
        raise CommandError(
            409,
            "Invalid active descriptor",
            "The device's active descriptor cannot be parsed.",
            "descriptor_invalid",
        ) from exc
    return descriptor, robotfile


def sanitize_issued_by(value: str | None) -> str:
    """Backward-compatible wrapper for the shared principal sanitizer."""
    return sanitize_principal(value)


def create_command(
    session: Session,
    device_id: uuid.UUID,
    *,
    name: str,
    params: Any,
    issued_by: str | None,
    settings: Settings,
    now: datetime | None = None,
    retry_of_id: uuid.UUID | None = None,
) -> Command:
    """Validate and persist a pending command against the active descriptor."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    device = session.get(Device, device_id)
    if device is None:
        raise CommandError(
            404,
            "Device not found",
            f"Device {device_id} was not found.",
            "device_not_found",
        )
    if not device_is_compatible(session, device):
        raise CommandError(
            409,
            "Device non compatibile",
            "Hardware or firmware is not active in the catalog; command not queued.",
            "device_incompatible",
        )
    if device.status == "disabled":
        raise CommandError(
            409,
            "Device disabled",
            f"Device {device_id} is disabled; command not queued.",
            "device_disabled",
        )
    state = session.get(DeviceState, device_id)
    interval = heartbeat_interval_for(session, device)
    online = compute_online(
        device_status=device.status,
        last_seen_at=(state.last_seen_at if state else None) or device.last_seen_at,
        heartbeat_interval_s=interval,
        settings=settings,
        now=current,
        contact_required_from=state.contact_required_from if state else None,
    )
    if not online:
        raise CommandError(
            409,
            "Device offline",
            f"Device {device_id} is offline; command not queued.",
            "device_offline",
        )

    descriptor, robotfile = _active_robotfile(session, device, settings)
    if not isinstance(name, str) or not name.strip():
        raise CommandError(
            422,
            "Invalid command",
            "`name` must be a non-empty string.",
            "invalid_command",
        )
    command_def = robotfile.command(name)
    if command_def is None:
        raise CommandError(
            422,
            "Unknown command",
            f"Command `{name}` is not declared in the active descriptor.",
            "unknown_command",
        )
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise CommandError(
            422,
            "Invalid command params",
            "`params` must be an object.",
            "invalid_params",
            errors=[{"loc": ["body", "params"], "msg": "must be an object"}],
        )
    validated, issues = validate_fields(command_def.params, params, path_prefix="params")
    if issues:
        raise CommandError(
            422,
            "Invalid command params",
            f"Parameters for command `{name}` failed validation.",
            "invalid_params",
            errors=[issue.to_dict() for issue in issues],
        )

    command = Command(
        id=uuid.uuid4(),
        device_id=device.id,
        descriptor_id=descriptor.id,
        name=command_def.name,
        params=validated,
        status="pending",
        issued_by=sanitize_principal(issued_by),
        issued_at=current,
        expires_at=current + timedelta(seconds=command_def.timeout_s),
        attempts=0,
        retry_of_id=retry_of_id,
    )
    session.add(command)
    session.commit()
    logger.info(
        "command queued",
        extra={
            "event": "command_created",
            "command_id": str(command.id),
            "device_id": str(device.id),
            "command_name": command.name,
            "descriptor_id": str(descriptor.id),
            "expires_at": iso_utc(command.expires_at),
            "actor": command.issued_by,
        },
    )
    return command


def command_payload(command: Command) -> dict[str, Any]:
    """Build the downlink command document published on MQTT."""
    return {
        "spec_version": "1",
        "command_id": str(command.id),
        "device_id": str(command.device_id),
        "name": command.name,
        "params": command.params,
        "issued_at": iso_utc(command.issued_at),
        "expires_at": iso_utc(command.expires_at),
    }


def _parse_uuid_field(payload: dict[str, Any], path: str = "payload.command_id") -> uuid.UUID:
    value = payload.get("command_id")
    if not isinstance(value, str):
        raise ValueError(f"`{path}` must be a UUID string")
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"`{path}` must be a valid UUID") from exc


def _precheck_command_event(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime,
    trusted: bool = False,
) -> tuple[
    CommandEventResult | None,
    Device | None,
    Message | None,
    str,
]:
    device_id = envelope.device_id
    assert device_id is not None
    dedupe_key = _dedupe_key(device_id, envelope.message_id)
    existing = _find_message(session, dedupe_key)
    if existing is not None:
        previous_outcome = existing.outcome
        previous_error = existing.error
        session.rollback()
        return (
            CommandEventResult(
                status="duplicate",
                outcome="duplicate",
                device_id=device_id,
                error=_load_error(previous_error) if previous_outcome != "ok" else None,
            ),
            None,
            None,
            dedupe_key,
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
            channel=None,
            payload=envelope.payload,
            outcome="rejected",
            error=error,
            message_id=envelope.message_id,
            recorded_at=now,
        )
        session.commit()
        return (
            CommandEventResult(
                status="rejected",
                outcome="rejected",
                device_id=device_id,
                error=error,
            ),
            None,
            None,
            dedupe_key,
        )
    auth_error = authenticate_device(session, envelope, settings, trusted=trusted)
    if auth_error is not None:
        _record_event_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=now,
            outcome="rejected",
            error=auth_error,
        )
        session.commit()
        return (
            CommandEventResult(
                status="rejected",
                outcome="rejected",
                device_id=device_id,
                error=auth_error,
            ),
            None,
            None,
            dedupe_key,
        )

    if device.status == "disabled":
        error = _error_detail("device_disabled", "Device is disabled", "device_id")
        _record_event_message(
            session,
            device_id=device_id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=now,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return (
            CommandEventResult(
                status="rejected",
                outcome="rejected",
                device_id=device_id,
                error=error,
            ),
            None,
            None,
            dedupe_key,
        )
    return None, device, None, dedupe_key


def _validate_event_keys(
    payload: dict[str, Any],
    allowed: set[str],
) -> dict[str, Any] | None:
    for key in payload:
        if key not in allowed:
            return _error_detail("unknown_field", f"Unknown field `{key}`", f"payload.{key}")
    return None


def apply_command_ack(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime | None = None,
    trusted: bool = False,
) -> CommandEventResult:
    current = ensure_utc(now or utcnow())
    assert current is not None
    early, device, _, dedupe_key = _precheck_command_event(
        session, envelope, settings, now=current, trusted=trusted
    )
    if early is not None:
        return early
    assert device is not None
    payload = envelope.payload
    error = _validate_event_keys(payload, {"command_id", "status", "reason"})
    command_uuid: uuid.UUID | None = None
    if error is None:
        try:
            command_uuid = _parse_uuid_field(payload)
        except ValueError as exc:
            error = _error_detail("invalid_payload", str(exc), "payload.command_id")
    if error is None and payload.get("status") not in ("accepted", "rejected"):
        error = _error_detail(
            "invalid_payload",
            "`payload.status` must be one of: accepted, rejected",
            "payload.status",
        )
    if error is None and "reason" in payload:
        reason = payload["reason"]
        if not isinstance(reason, str) or len(reason) > 512:
            error = _error_detail(
                "invalid_payload",
                "`payload.reason` must be a string of at most 512 characters",
                "payload.reason",
            )
    if error is not None:
        _record_event_message(
            session,
            device_id=device.id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return CommandEventResult(
            status="rejected",
            outcome="rejected",
            device_id=device.id,
            error=error,
        )
    assert command_uuid is not None
    command = session.get(Command, command_uuid)
    if command is None or command.device_id != device.id:
        error = _error_detail(
            "unknown_command",
            f"Command {command_uuid} was not found for this device",
            "payload.command_id",
        )
        _record_event_message(
            session,
            device_id=device.id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return CommandEventResult(
            status="rejected",
            outcome="rejected",
            device_id=device.id,
            command_id=command_uuid,
            error=error,
        )

    state = session.get(DeviceState, device.id)
    touch_contact(session, device, state, settings=settings, now=current)
    late = False
    ack_status = payload["status"]
    if command.status in TERMINAL_STATUSES:
        late = True
        command.late_result = {
            "event": "command_ack",
            "command_id": str(command_uuid),
            "status": ack_status,
            "reason": payload.get("reason"),
        }
        command.late_result_at = current
        logger.info(
            "late command ack stored without changing terminal status",
            extra={
                "event": "command_late_ack",
                "command_id": str(command_uuid),
                "device_id": str(device.id),
                "command_status": command.status,
            },
        )
    elif ack_status == "accepted":
        if command.status in ("pending", "sent"):
            command.status = "acked"
            command.acked_at = current
    else:
        command.status = "failed"
        command.acked_at = current
        command.completed_at = current
        command.error = payload.get("reason") or "Command rejected by device"
        logger.info(
            "command rejected by device",
            extra={
                "event": "command_rejected_by_device",
                "command_id": str(command_uuid),
                "device_id": str(device.id),
            },
        )

    _record_event_message(
        session,
        device_id=device.id,
        dedupe_key=dedupe_key,
        envelope=envelope,
        now=current,
        outcome="ok",
    )
    session.commit()
    logger.info(
        "command ack handled",
        extra={
            "event": "command_ack_handled",
            "command_id": str(command_uuid),
            "device_id": str(device.id),
            "ack_status": ack_status,
            "command_status": command.status,
            "late": late,
        },
    )
    return CommandEventResult(
        status="accepted",
        outcome="ok",
        device_id=device.id,
        command_id=command_uuid,
        command_status=command.status,
        late=late,
    )


def apply_command_result(
    session: Session,
    envelope: Envelope,
    settings: Settings,
    *,
    now: datetime | None = None,
    trusted: bool = False,
) -> CommandEventResult:
    current = ensure_utc(now or utcnow())
    assert current is not None
    early, device, _, dedupe_key = _precheck_command_event(
        session, envelope, settings, now=current, trusted=trusted
    )
    if early is not None:
        return early
    assert device is not None
    payload = envelope.payload
    error = _validate_event_keys(payload, {"command_id", "status", "result", "error"})
    command_uuid: uuid.UUID | None = None
    if error is None:
        try:
            command_uuid = _parse_uuid_field(payload)
        except ValueError as exc:
            error = _error_detail("invalid_payload", str(exc), "payload.command_id")
    if error is None and payload.get("status") not in ("succeeded", "failed"):
        error = _error_detail(
            "invalid_payload",
            "`payload.status` must be one of: succeeded, failed",
            "payload.status",
        )
    if error is None and "result" in payload and not isinstance(payload["result"], dict):
        error = _error_detail(
            "invalid_payload", "`payload.result` must be an object", "payload.result"
        )
    if error is None and "error" in payload:
        result_error = payload["error"]
        if not isinstance(result_error, str) or len(result_error) > 512:
            error = _error_detail(
                "invalid_payload",
                "`payload.error` must be a string of at most 512 characters",
                "payload.error",
            )
    if error is not None:
        _record_event_message(
            session,
            device_id=device.id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return CommandEventResult(
            status="rejected",
            outcome="rejected",
            device_id=device.id,
            error=error,
        )
    assert command_uuid is not None
    command = session.get(Command, command_uuid)
    if command is None or command.device_id != device.id:
        error = _error_detail(
            "unknown_command",
            f"Command {command_uuid} was not found for this device",
            "payload.command_id",
        )
        _record_event_message(
            session,
            device_id=device.id,
            dedupe_key=dedupe_key,
            envelope=envelope,
            now=current,
            outcome="rejected",
            error=error,
        )
        session.commit()
        return CommandEventResult(
            status="rejected",
            outcome="rejected",
            device_id=device.id,
            command_id=command_uuid,
            error=error,
        )

    state = session.get(DeviceState, device.id)
    touch_contact(session, device, state, settings=settings, now=current)
    result_status = payload["status"]
    late = False
    if command.status in TERMINAL_STATUSES:
        late = True
        command.late_result = dict(payload)
        command.late_result_at = current
        logger.info(
            "late command result stored without changing terminal status",
            extra={
                "event": "command_late_result",
                "command_id": str(command_uuid),
                "device_id": str(device.id),
                "command_status": command.status,
                "late_status": result_status,
            },
        )
    else:
        command.status = result_status
        command.completed_at = current
        if "result" in payload:
            command.result = dict(payload["result"]) if payload["result"] is not None else {}
        elif result_status == "succeeded":
            command.result = {}
        if result_status == "failed":
            command.error = payload.get("error") or "Command failed"
        else:
            command.error = None

    _record_event_message(
        session,
        device_id=device.id,
        dedupe_key=dedupe_key,
        envelope=envelope,
        now=current,
        outcome="ok",
    )
    session.commit()
    logger.info(
        "command result handled",
        extra={
            "event": "command_result_handled",
            "command_id": str(command_uuid),
            "device_id": str(device.id),
            "result_status": result_status,
            "command_status": command.status,
            "late": late,
        },
    )
    return CommandEventResult(
        status="accepted",
        outcome="ok",
        device_id=device.id,
        command_id=command_uuid,
        command_status=command.status,
        late=late,
    )


def command_timeout_sweep(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> CommandTimeoutResult:
    current = ensure_utc(now or utcnow())
    assert current is not None
    commands = session.scalars(
        select(Command)
        .where(
            Command.status.in_(tuple(NON_TERMINAL_STATUSES)),
            Command.expires_at <= current,
        )
        .order_by(Command.expires_at.asc())
    ).all()
    timed_out: list[uuid.UUID] = []
    for command in commands:
        command.status = "timeout"
        command.completed_at = current
        if not command.error:
            command.error = "Command timed out"
        timed_out.append(command.id)
        logger.info(
            "command timed out",
            extra={
                "event": "command_timeout",
                "command_id": str(command.id),
                "device_id": str(command.device_id),
                "command_name": command.name,
            },
        )
    if commands:
        session.commit()
    return CommandTimeoutResult(timed_out=timed_out)


def set_device_status(
    session: Session,
    device_id: uuid.UUID,
    new_status: str,
    *,
    now: datetime | None = None,
    actor: str | None = None,
) -> Device:
    """Enable or disable a device; disabled devices are never online."""
    current = ensure_utc(now or utcnow())
    assert current is not None
    if new_status not in ("active", "disabled"):
        raise CommandError(
            422,
            "Invalid device status",
            "status must be one of: active, disabled.",
            "invalid_status",
        )
    device = session.get(Device, device_id)
    if device is None:
        raise CommandError(
            404,
            "Device not found",
            f"Device {device_id} was not found.",
            "device_not_found",
        )
    if new_status == "active" and not device_is_compatible(session, device):
        raise CommandError(
            409,
            "Device non compatibile",
            "Hardware or firmware is not active in the catalog; device cannot be enabled.",
            "device_incompatible",
        )
    if device.status == new_status:
        return device
    previous = device.status
    device.status = new_status
    device.compatibility_disabled = False
    device.updated_at = current
    state = session.get(DeviceState, device_id)
    if state is None:
        state = DeviceState(
            device_id=device_id,
            online=False,
            last_seen_at=None,
            last_heartbeat_at=None,
            contact_required_from=None,
            updated_at=current,
        )
        session.add(state)
    state.online = False
    state.updated_at = current
    if new_status == "active":
        # Staying offline until a fresh valid message matches the state model.
        state.contact_required_from = current
    else:
        state.contact_required_from = None
    session.commit()
    logger.info(
        "device status changed",
        extra={
            "event": "device_disabled" if new_status == "disabled" else "device_enabled",
            "device_id": str(device.id),
            "hardware_uid": device.hardware_uid,
            "from_status": previous,
            "to_status": new_status,
            "actor": sanitize_principal(actor),
        },
    )
    return device


def retry_command(
    session: Session,
    command_id: uuid.UUID,
    *,
    issued_by: str | None,
    settings: Settings,
    now: datetime | None = None,
) -> Command:
    """Create a new command from a failed/timed-out command (explicit retry)."""
    original = session.get(Command, command_id)
    if original is None:
        raise CommandError(
            404,
            "Command not found",
            f"Command {command_id} was not found.",
            "command_not_found",
        )
    if original.status not in ("failed", "timeout"):
        raise CommandError(
            409,
            "Command not retryable",
            "Only failed or timed-out commands can be retried explicitly.",
            "command_not_retryable",
        )
    new_command = create_command(
        session,
        original.device_id,
        name=original.name,
        params=dict(original.params or {}),
        issued_by=issued_by,
        settings=settings,
        now=now,
        retry_of_id=original.id,
    )
    logger.info(
        "command retry created",
        extra={
            "event": "command_retry_created",
            "command_id": str(new_command.id),
            "retry_of_id": str(original.id),
            "device_id": str(original.device_id),
            "command_name": new_command.name,
            "actor": new_command.issued_by,
        },
    )
    return new_command
