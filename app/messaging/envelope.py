"""Common uplink envelope parsing and reply builders (MQTT contract v1)."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.descriptor.parser import HARDWARE_UID_RE

from .errors import EnvelopeError

SPEC_VERSION = "1"
ENVELOPE_KEYS = {
    "spec_version",
    "message_id",
    "type",
    "device_id",
    "channel",
    "sent_at",
    "payload",
    "device_token",
}
MESSAGE_TYPES = {
    "enroll",
    "register",
    "heartbeat",
    "channel_data",
    "command_ack",
    "command_result",
}
CHANNEL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
TOPIC_PREFIX = "dm/v1/"
MAX_JSON_DEPTH = 16
MAX_JSON_NODES = 5000


@dataclass(frozen=True)
class Envelope:
    """Validated uplink envelope."""

    spec_version: str
    message_id: uuid.UUID
    type: str
    device_id: uuid.UUID | None
    channel: str | None
    sent_at: datetime
    payload: dict[str, Any]
    topic: str
    raw_size: int
    device_token: str | None = None


def normalize_topic(topic: str) -> str:
    """Normalize an MQTT topic or an AMQP routing key to slash form."""
    value = topic.strip()
    if value.startswith("/"):
        value = value.lstrip("/")
    if "/" not in value and "." in value:
        value = value.replace(".", "/")
    return value.rstrip("/")


def routing_key(topic: str) -> str:
    """Map an MQTT topic to the RabbitMQ MQTT plugin routing key."""
    return topic.strip("/").replace("/", ".")


def topic_for_message(kind: str, device_id: uuid.UUID) -> str:
    if kind == "register":
        return f"dm/v1/{device_id}/up/register"
    if kind == "heartbeat":
        return f"dm/v1/{device_id}/up/heartbeat"
    raise ValueError(f"Unsupported uplink kind: {kind}")


def enroll_reply_topic(hardware_uid: str) -> str:
    return f"dm/v1/enroll/{hardware_uid}/reply"


def register_ack_topic(device_id: uuid.UUID | str) -> str:
    return f"dm/v1/{device_id}/down/register-ack"


def parse_rfc3339_timestamp(value: Any, path: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise EnvelopeError(f"`{path}` must be an RFC 3339 timestamp", path=path)
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise EnvelopeError(f"`{path}` must be an RFC 3339 timestamp", path=path) from exc
    if parsed.tzinfo is None:
        raise EnvelopeError(f"`{path}` must include a UTC offset", path=path)
    return parsed.astimezone(UTC)


def _parse_uuid(value: Any, path: str) -> uuid.UUID:
    if not isinstance(value, str):
        raise EnvelopeError(f"`{path}` must be a UUID string", path=path)
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise EnvelopeError(f"`{path}` must be a valid UUID", path=path) from exc


def _topic_kind(topic: str) -> tuple[str, uuid.UUID | None, str | None]:
    """Return (message type, device id, channel) expected by an uplink topic."""
    if not topic.startswith(TOPIC_PREFIX):
        raise EnvelopeError("Topic is outside the dm/v1/ namespace", path="topic")
    parts = topic[len(TOPIC_PREFIX) :].split("/")
    if parts == ["enroll"]:
        return "enroll", None, None
    if len(parts) < 2:
        raise EnvelopeError("Unsupported uplink topic", path="topic")
    device_id = _parse_uuid(parts[0], "topic")
    if len(parts) == 3 and parts[1] == "up":
        kind = parts[2]
        if kind == "register":
            return "register", device_id, None
        if kind == "heartbeat":
            return "heartbeat", device_id, None
        if kind == "command-ack":
            return "command_ack", device_id, None
        if kind == "command-result":
            return "command_result", device_id, None
    if len(parts) == 4 and parts[1] == "up" and parts[2] == "channel":
        channel = parts[3]
        if not CHANNEL_NAME_RE.match(channel):
            raise EnvelopeError("Invalid channel name in topic", path="topic")
        return "channel_data", device_id, channel
    raise EnvelopeError("Unsupported uplink topic", path="topic")


def _check_json_limits(
    value: Any,
    *,
    depth: int = 0,
    counter: list[int] | None = None,
) -> None:
    if counter is None:
        counter = [0]
    counter[0] += 1
    if counter[0] > MAX_JSON_NODES:
        raise EnvelopeError(f"Envelope exceeds the {MAX_JSON_NODES} node limit", path="$")
    if depth > MAX_JSON_DEPTH:
        raise EnvelopeError(
            f"Envelope exceeds the nesting depth limit of {MAX_JSON_DEPTH}",
            path="$",
        )
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or any(ord(ch) < 32 and ch not in "\t" for ch in key):
                raise EnvelopeError("Invalid JSON key", path="$")
            _check_json_limits(item, depth=depth + 1, counter=counter)
    elif isinstance(value, list):
        for item in value:
            _check_json_limits(item, depth=depth + 1, counter=counter)


def _strict_json_loads(raw: bytes) -> Any:
    def reject_constant(value: str) -> Any:
        raise ValueError(f"Invalid JSON constant {value}")

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EnvelopeError("Message body must be valid UTF-8 JSON", path="$") from exc
    try:
        return json.loads(text, parse_constant=reject_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise EnvelopeError(f"Invalid JSON body: {exc}", path="$") from exc


def _validate_payload(envelope_type: str, payload: Mapping[str, Any]) -> None:
    if envelope_type == "enroll":
        allowed = {"hardware_uid", "name", "robotfile"}
        for key in payload:
            if key not in allowed:
                raise EnvelopeError(f"Unknown field `{key}`", path=f"payload.{key}")
        if "hardware_uid" not in payload:
            raise EnvelopeError("`payload.hardware_uid` is required", path="payload.hardware_uid")
        hardware_uid = payload["hardware_uid"]
        if not isinstance(hardware_uid, str) or not HARDWARE_UID_RE.match(hardware_uid):
            raise EnvelopeError(
                "`payload.hardware_uid` must match ^[A-Za-z0-9_-]{8,64}$",
                path="payload.hardware_uid",
            )
        if "name" in payload:
            name = payload["name"]
            if not isinstance(name, str) or not (1 <= len(name) <= 128):
                raise EnvelopeError(
                    "`payload.name` must be a string of 1 to 128 characters",
                    path="payload.name",
                )
        if "robotfile" not in payload:
            raise EnvelopeError("`payload.robotfile` is required", path="payload.robotfile")
    elif envelope_type == "register":
        allowed = {"name", "robotfile"}
        for key in payload:
            if key not in allowed:
                raise EnvelopeError(f"Unknown field `{key}`", path=f"payload.{key}")
        if "name" in payload:
            name = payload["name"]
            if not isinstance(name, str) or not (1 <= len(name) <= 128):
                raise EnvelopeError(
                    "`payload.name` must be a string of 1 to 128 characters",
                    path="payload.name",
                )
        if "robotfile" not in payload:
            raise EnvelopeError("`payload.robotfile` is required", path="payload.robotfile")
    elif envelope_type == "heartbeat":
        allowed = {"uptime_s", "firmware_version"}
        for key in payload:
            if key not in allowed:
                raise EnvelopeError(f"Unknown field `{key}`", path=f"payload.{key}")
        if "uptime_s" in payload:
            uptime = payload["uptime_s"]
            if not isinstance(uptime, int) or isinstance(uptime, bool) or uptime < 0:
                raise EnvelopeError(
                    "`payload.uptime_s` must be a non-negative integer",
                    path="payload.uptime_s",
                )
        if "firmware_version" in payload:
            firmware = payload["firmware_version"]
            if not isinstance(firmware, str) or not (1 <= len(firmware) <= 64):
                raise EnvelopeError(
                    "`payload.firmware_version` must be a string of 1 to 64 characters",
                    path="payload.firmware_version",
                )


def parse_envelope(
    raw: bytes | str,
    topic: str,
    *,
    max_payload_bytes: int = 16 * 1024,
    max_descriptor_payload_bytes: int = 64 * 1024,
) -> Envelope:
    """Validate transport size, common envelope and topic/type consistency."""
    body = raw.encode("utf-8") if isinstance(raw, str) else raw
    normalized_topic = normalize_topic(topic)
    if len(body) > max_descriptor_payload_bytes:
        raise EnvelopeError(
            f"Message exceeds the {max_descriptor_payload_bytes} byte size limit",
            path="$",
        )

    if (
        any(ch in normalized_topic for ch in ("#", "+", "\\", "\x00"))
        or "//" in normalized_topic
        or any(part in ("", ".", "..") for part in normalized_topic.split("/"))
    ):
        raise EnvelopeError("Invalid topic", path="topic")

    document = _strict_json_loads(body)
    _check_json_limits(document)
    if not isinstance(document, Mapping):
        raise EnvelopeError("Envelope must be a JSON object", path="$")
    if not isinstance(document, dict):
        document = dict(document)

    for key in document:
        if key not in ENVELOPE_KEYS:
            raise EnvelopeError(f"Unknown envelope field `{key}`", path=str(key))

    for required in ("spec_version", "message_id", "type", "sent_at", "payload"):
        if required not in document:
            raise EnvelopeError(f"`{required}` is required", path=required)

    spec_version = document["spec_version"]
    if spec_version != SPEC_VERSION:
        raise EnvelopeError(
            f"Unsupported spec_version `{spec_version}`; expected `{SPEC_VERSION}`",
            path="spec_version",
        )

    expected_type, expected_device_id, expected_channel = _topic_kind(normalized_topic)
    message_type = document["type"]
    if not isinstance(message_type, str) or message_type not in MESSAGE_TYPES:
        raise EnvelopeError("Unknown message type", path="type")
    if message_type != expected_type:
        raise EnvelopeError(
            f"Message type `{message_type}` does not match topic `{normalized_topic}`",
            path="type",
        )

    if message_type not in ("enroll", "register") and len(body) > max_payload_bytes:
        raise EnvelopeError(
            f"Message exceeds the {max_payload_bytes} byte size limit",
            path="$",
        )

    message_id = _parse_uuid(document["message_id"], "message_id")

    device_id: uuid.UUID | None = None
    if "device_id" in document and document["device_id"] is not None:
        device_id = _parse_uuid(document["device_id"], "device_id")
    if expected_device_id is None:
        if device_id is not None:
            raise EnvelopeError("`device_id` must be absent for enroll", path="device_id")
    else:
        if device_id is None:
            raise EnvelopeError("`device_id` is required", path="device_id")
        if device_id != expected_device_id:
            raise EnvelopeError("`device_id` does not match the topic", path="device_id")

    channel = document.get("channel")
    if expected_channel is not None:
        if channel is None:
            raise EnvelopeError("`channel` is required for channel data", path="channel")
        if not isinstance(channel, str) or channel != expected_channel:
            raise EnvelopeError("`channel` does not match the topic", path="channel")
    elif channel is not None:
        raise EnvelopeError("`channel` is not allowed for this message type", path="channel")

    sent_at = parse_rfc3339_timestamp(document["sent_at"], "sent_at")

    device_token = document.get("device_token")
    if expected_type == "enroll":
        if device_token is not None:
            raise EnvelopeError("`device_token` is not allowed for enroll", path="device_token")
    elif device_token is not None:
        if (
            not isinstance(device_token, str)
            or not (8 <= len(device_token) <= 512)
            or any(not ch.isprintable() for ch in device_token)
        ):
            raise EnvelopeError(
                "`device_token` must be a printable string of 8 to 512 characters",
                path="device_token",
            )

    payload = document["payload"]
    if not isinstance(payload, Mapping):
        raise EnvelopeError("`payload` must be a JSON object", path="payload")
    payload_dict = dict(payload)
    _validate_payload(message_type, payload_dict)

    return Envelope(
        spec_version=SPEC_VERSION,
        message_id=message_id,
        type=message_type,
        device_id=device_id,
        channel=expected_channel,
        sent_at=sent_at,
        payload=payload_dict,
        topic=normalized_topic,
        raw_size=len(body),
        device_token=device_token,
    )


def enroll_ack_accepted(
    *,
    device_id: uuid.UUID | str,
    device_token: str,
    heartbeat_interval_s: int,
) -> dict[str, Any]:
    return {
        "spec_version": SPEC_VERSION,
        "message_id": str(uuid.uuid4()),
        "type": "enroll_ack",
        "status": "accepted",
        "device_id": str(device_id),
        "device_token": device_token,
        "heartbeat_interval_s": heartbeat_interval_s,
    }


def enroll_ack_rejected(error: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "spec_version": SPEC_VERSION,
        "message_id": str(uuid.uuid4()),
        "type": "enroll_ack",
        "status": "rejected",
        "error": dict(error),
    }


def register_ack(
    *,
    status: str,
    descriptor_id: uuid.UUID | str | None = None,
    error: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "spec_version": SPEC_VERSION,
        "message_id": str(uuid.uuid4()),
        "type": "register_ack",
        "status": status,
    }
    if descriptor_id is not None:
        result["descriptor_id"] = str(descriptor_id)
    if error is not None:
        result["error"] = dict(error)
    return result
