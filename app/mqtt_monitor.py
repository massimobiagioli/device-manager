"""Unified MQTT event log for the per-device monitor widget."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import iso_utc, utcnow
from app.logging import sanitize_text
from app.persistence.models import MqttEvent

SENSITIVE_KEY_PARTS = ("password", "token", "secret", "authorization", "credential")
MAX_STRING_LENGTH = 4000
MAX_PAYLOAD_BYTES = 32_768
MAX_LIST_ITEMS = 200
MAX_DICT_ITEMS = 100


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def sanitize_mqtt_payload(value: Any, *, depth: int = 0) -> Any:
    """Recursively redact secrets, omit RobotFile blobs and truncate large payloads."""
    if depth > 12:
        return "…"
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        items = list(value.items())
        for key, item in items[:MAX_DICT_ITEMS]:
            key_text = str(key)
            if _is_sensitive(key_text):
                cleaned[key_text] = "********"
            elif key_text.lower() == "robotfile":
                cleaned[key_text] = "…[RobotFile omesso]"
            else:
                cleaned[key_text] = sanitize_mqtt_payload(item, depth=depth + 1)
        if len(items) > MAX_DICT_ITEMS:
            cleaned["_truncated"] = f"…[{len(items) - MAX_DICT_ITEMS} campi omessi]"
        return cleaned
    if isinstance(value, (list, tuple)):
        cleaned_list = [
            sanitize_mqtt_payload(item, depth=depth + 1) for item in list(value)[:MAX_LIST_ITEMS]
        ]
        if len(value) > MAX_LIST_ITEMS:
            cleaned_list.append("…")
        return cleaned_list
    if isinstance(value, str):
        sanitized = sanitize_text(value)
        if len(sanitized) > MAX_STRING_LENGTH:
            return sanitized[:MAX_STRING_LENGTH] + "…"
        return sanitized
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return sanitize_text(str(value))[:MAX_STRING_LENGTH]


def _enforce_payload_limit(value: Any) -> Any:
    if value is None:
        return None
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    except TypeError, ValueError:
        return {"_truncated": True, "preview": sanitize_text(str(value))[:512]}
    if len(encoded.encode("utf-8")) <= MAX_PAYLOAD_BYTES:
        return value
    return {
        "_truncated": True,
        "preview": encoded[: MAX_PAYLOAD_BYTES - 512] + "…",
    }


def sanitize_event_error(error: Any) -> str | None:
    if error is None:
        return None
    if isinstance(error, dict):
        code = sanitize_text(str(error.get("code") or "invalid_payload"))[:80]
        message = sanitize_text(str(error.get("message") or "Message rejected"))
        path = sanitize_text(str(error.get("path") or "$"))[:120]
        text = f"{code}: {message} ({path})"
    else:
        text = sanitize_text(str(error))
    return text[:500]


def record_mqtt_event(
    session: Session,
    *,
    device_id: uuid.UUID | None,
    direction: str,
    topic: str,
    kind: str | None = None,
    channel: str | None = None,
    payload: Any = None,
    outcome: str = "ok",
    error: Any = None,
    message_id: uuid.UUID | None = None,
    command_id: str | None = None,
    recorded_at: datetime | None = None,
    dedupe: bool = True,
) -> MqttEvent:
    """Add or update one sanitized monitor event in the caller transaction."""
    if direction not in ("in", "out"):
        raise ValueError(f"Invalid MQTT event direction: {direction}")
    if outcome not in ("ok", "rejected", "sent", "failed"):
        raise ValueError(f"Invalid MQTT event outcome: {outcome}")
    command_text = str(command_id)[:64] if command_id is not None else None
    existing: MqttEvent | None = None
    if dedupe and direction == "in" and message_id is not None:
        conditions = [
            MqttEvent.message_id == message_id,
            MqttEvent.direction == "in",
        ]
        if device_id is None:
            conditions.append(MqttEvent.device_id.is_(None))
        else:
            conditions.append(MqttEvent.device_id == device_id)
        existing = session.scalar(select(MqttEvent).where(*conditions))
    elif dedupe and direction == "out" and command_text is not None:
        existing = session.scalar(
            select(MqttEvent).where(
                MqttEvent.command_id == command_text,
                MqttEvent.direction == "out",
                MqttEvent.kind == (kind or "command"),
            )
        )
    elif (
        dedupe
        and direction == "out"
        and message_id is not None
        and kind in ("register_ack", "enroll_ack")
    ):
        conditions = [
            MqttEvent.message_id == message_id,
            MqttEvent.direction == "out",
            MqttEvent.kind == kind,
        ]
        if device_id is None:
            conditions.append(MqttEvent.device_id.is_(None))
        else:
            conditions.append(MqttEvent.device_id == device_id)
        existing = session.scalar(select(MqttEvent).where(*conditions))

    cleaned_payload = _enforce_payload_limit(sanitize_mqtt_payload(payload))
    cleaned_error = sanitize_event_error(error)
    timestamp = recorded_at or utcnow()
    if existing is not None:
        existing.topic = (topic or "")[:255]
        existing.kind = kind
        existing.channel = channel
        existing.payload = cleaned_payload
        existing.outcome = outcome
        existing.error = cleaned_error
        existing.recorded_at = timestamp
        return existing
    event = MqttEvent(
        device_id=device_id,
        direction=direction,
        topic=(topic or "")[:255],
        kind=kind,
        channel=channel,
        payload=cleaned_payload,
        outcome=outcome,
        error=cleaned_error,
        message_id=message_id,
        command_id=command_text,
        recorded_at=timestamp,
    )
    session.add(event)
    return event


def mqtt_event_to_dict(event: MqttEvent) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "direction": event.direction,
        "topic": event.topic,
        "kind": event.kind,
        "channel": event.channel,
        "payload": event.payload,
        "outcome": event.outcome,
        "error": event.error,
        "message_id": str(event.message_id) if event.message_id else None,
        "command_id": event.command_id,
        "recorded_at": iso_utc(event.recorded_at),
    }
