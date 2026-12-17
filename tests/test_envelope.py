from __future__ import annotations

import json
import uuid

import pytest

from app.messaging import EnvelopeError, parse_envelope
from app.messaging.envelope import (
    enroll_ack_accepted,
    enroll_ack_rejected,
    normalize_topic,
    register_ack,
    register_ack_topic,
    routing_key,
    topic_for_message,
)
from tests.support import enroll_envelope, heartbeat_envelope, register_envelope

ROBOTFILE = {
    "robotfile": "1",
    "name": "demo-device",
    "hardware": "esp32",
    "firmware_version": "1.0.0",
    "heartbeat_interval_s": 30,
    "channels": [],
    "commands": [],
}


def test_parse_valid_enroll_envelope() -> None:
    message_id = str(uuid.uuid4())
    envelope_json = enroll_envelope("esp32-a1b2c3d4e5f6", ROBOTFILE, message_id=message_id)
    raw = json.dumps(envelope_json).encode()
    envelope = parse_envelope(raw, "dm/v1/enroll")
    assert envelope.type == "enroll"
    assert str(envelope.message_id) == message_id
    assert envelope.device_id is None
    assert envelope.payload["hardware_uid"] == "esp32-a1b2c3d4e5f6"
    assert envelope.topic == "dm/v1/enroll"


def test_parse_valid_register_and_heartbeat_from_routing_key() -> None:
    device_id = uuid.uuid4()
    register = register_envelope(device_id, ROBOTFILE)
    envelope = parse_envelope(
        json.dumps(register).encode(), routing_key(f"dm/v1/{device_id}/up/register")
    )
    assert envelope.type == "register"
    assert envelope.device_id == device_id

    heartbeat = heartbeat_envelope(device_id)
    envelope = parse_envelope(json.dumps(heartbeat).encode(), f"dm/v1/{device_id}/up/heartbeat")
    assert envelope.type == "heartbeat"
    assert envelope.device_id == device_id
    assert envelope.payload["uptime_s"] == 10


def test_parse_yaml_string_robotfile_is_accepted_by_envelope() -> None:
    envelope = parse_envelope(
        json.dumps(enroll_envelope("esp32-a1b2c3d4e5f6", "robotfile: '1'")).encode(),
        "dm/v1/enroll",
    )
    assert isinstance(envelope.payload["robotfile"], str)


def test_topic_helpers_and_normalization() -> None:
    assert normalize_topic("dm.v1.enroll") == "dm/v1/enroll"
    assert normalize_topic("/dm/v1/enroll/") == "dm/v1/enroll"
    assert routing_key("dm/v1/enroll") == "dm.v1.enroll"
    device_id = uuid.uuid4()
    assert topic_for_message("register", device_id) == f"dm/v1/{device_id}/up/register"
    assert register_ack_topic(device_id) == f"dm/v1/{device_id}/down/register-ack"


def test_envelope_rejects_malformed_json_unknown_fields_and_bad_uuid() -> None:
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(b"{not json", "dm/v1/enroll")
    assert exc_info.value.path == "$"

    invalid = enroll_envelope("esp32-a1b2c3d4e5f6", ROBOTFILE)
    invalid["extra"] = True
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(invalid).encode(), "dm/v1/enroll")
    assert exc_info.value.path == "extra"

    invalid = enroll_envelope("esp32-a1b2c3d4e5f6", ROBOTFILE)
    invalid["message_id"] = "not-a-uuid"
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(invalid).encode(), "dm/v1/enroll")
    assert exc_info.value.path == "message_id"


@pytest.mark.parametrize(
    ("mutate", "expected_path"),
    [
        (lambda e: e.update({"spec_version": "2"}), "spec_version"),
        (lambda e: e.update({"type": "heartbeat"}), "type"),
        (lambda e: e["payload"].pop("hardware_uid"), "payload.hardware_uid"),
        (lambda e: e["payload"].update({"hardware_uid": "short"}), "payload.hardware_uid"),
        (lambda e: e["payload"].pop("robotfile"), "payload.robotfile"),
        (lambda e: e.update({"sent_at": "2026-12-17T12:00:00"}), "sent_at"),
        (lambda e: e.update({"device_id": str(uuid.uuid4())}), "device_id"),
        (lambda e: e["payload"].update({"unknown": 1}), "payload.unknown"),
    ],
)
def test_enroll_envelope_validation_paths(mutate, expected_path: str) -> None:
    envelope = enroll_envelope("esp32-a1b2c3d4e5f6", ROBOTFILE)
    mutate(envelope)
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(envelope).encode(), "dm/v1/enroll")
    assert exc_info.value.code == "invalid_payload"
    assert exc_info.value.path == expected_path


def test_device_id_and_channel_must_match_topic() -> None:
    device_id = uuid.uuid4()
    other_id = uuid.uuid4()
    register = register_envelope(device_id, ROBOTFILE)
    register["device_id"] = str(other_id)
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(register).encode(), f"dm/v1/{device_id}/up/register")
    assert exc_info.value.path == "device_id"

    heartbeat = heartbeat_envelope(device_id)
    heartbeat["channel"] = "telemetry"
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(heartbeat).encode(), f"dm/v1/{device_id}/up/heartbeat")
    assert exc_info.value.path == "channel"


def test_size_limits_distinguish_normal_and_descriptor_messages() -> None:
    device_id = uuid.uuid4()
    heartbeat = heartbeat_envelope(device_id)
    heartbeat["payload"]["padding"] = "x" * (17 * 1024)
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(
            json.dumps(heartbeat).encode(),
            f"dm/v1/{device_id}/up/heartbeat",
            max_payload_bytes=16 * 1024,
            max_descriptor_payload_bytes=64 * 1024,
        )
    assert "size limit" in exc_info.value.message

    too_large = b"{" + b" " * (64 * 1024 + 1) + b"}"
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(
            too_large,
            "dm/v1/enroll",
            max_payload_bytes=16 * 1024,
            max_descriptor_payload_bytes=64 * 1024,
        )
    assert "size limit" in exc_info.value.message


def test_nan_json_and_non_object_payload_rejected() -> None:
    device_id = uuid.uuid4()
    raw = (
        '{"spec_version":"1","message_id":"' + str(uuid.uuid4()) + '","type":"heartbeat",'
        f'"device_id":"{device_id}","sent_at":"2026-12-17T12:00:00Z","payload":{{"uptime_s":NaN}}}}'
    )
    with pytest.raises(EnvelopeError):
        parse_envelope(raw.encode(), f"dm/v1/{device_id}/up/heartbeat")

    heartbeat = heartbeat_envelope(device_id)
    heartbeat["payload"] = []
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(heartbeat).encode(), f"dm/v1/{device_id}/up/heartbeat")
    assert exc_info.value.path == "payload"


def test_reply_builders_have_stable_shapes() -> None:
    device_id = uuid.uuid4()
    accepted = enroll_ack_accepted(
        device_id=device_id, device_token="opaque-token", heartbeat_interval_s=30
    )
    assert accepted["type"] == "enroll_ack"
    assert accepted["status"] == "accepted"
    assert accepted["device_id"] == str(device_id)
    assert accepted["device_token"] == "opaque-token"
    assert accepted["heartbeat_interval_s"] == 30

    rejected = enroll_ack_rejected({"code": "invalid_robotfile", "message": "bad", "path": "name"})
    assert rejected["status"] == "rejected"
    assert rejected["error"]["path"] == "name"
    assert "device_token" not in rejected

    ack = register_ack(status="accepted", descriptor_id=device_id)
    assert ack["type"] == "register_ack"
    assert ack["descriptor_id"] == str(device_id)
    assert register_ack(status="rejected", error={"code": "x"})["status"] == "rejected"


def test_invalid_topics_and_deep_json_are_rejected() -> None:
    original = enroll_envelope("esp32-a1b2c3d4e5f6", ROBOTFILE)
    body = json.dumps(original).encode()
    for topic in ("dm/v1/enroll/extra", "dm/v1/enroll/../x", "dm/v1/#/enroll", "dm/v2/enroll"):
        with pytest.raises(EnvelopeError) as exc_info:
            parse_envelope(body, topic)
        assert exc_info.value.path in ("topic", "type", "device_id")

    deep = "[" * 25 + "0" + "]" * 25
    raw = (
        '{"spec_version":"1","message_id":"'
        + str(uuid.uuid4())
        + '","type":"enroll","sent_at":"2026-12-17T12:00:00Z","payload":{"hardware_uid":'
        '"esp32-a1b2c3d4e5f6","robotfile":' + deep + "}}"
    )
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(raw.encode(), "dm/v1/enroll")
    assert exc_info.value.path == "$"
    assert "nesting depth" in exc_info.value.message


def test_reply_and_downlink_topics_are_not_accepted_as_uplink() -> None:
    device_id = uuid.uuid4()
    register = register_envelope(device_id, ROBOTFILE)
    for topic in (
        f"dm/v1/{device_id}/down/register-ack",
        f"dm/v1/{device_id}/up/register/reply",
        f"dm/v1/enroll/{device_id}/reply",
    ):
        with pytest.raises(EnvelopeError):
            parse_envelope(json.dumps(register).encode(), topic)


def test_device_token_is_parsed_for_uplinks_and_rejected_for_enroll() -> None:
    device_id = uuid.uuid4()
    heartbeat = heartbeat_envelope(device_id, device_token="device-token-123")
    envelope = parse_envelope(json.dumps(heartbeat).encode(), f"dm/v1/{device_id}/up/heartbeat")
    assert envelope.device_token == "device-token-123"
    assert "device_token" not in envelope.payload

    no_token = heartbeat_envelope(device_id)
    assert (
        parse_envelope(
            json.dumps(no_token).encode(), f"dm/v1/{device_id}/up/heartbeat"
        ).device_token
        is None
    )

    bad = heartbeat_envelope(device_id, device_token="short")
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(bad).encode(), f"dm/v1/{device_id}/up/heartbeat")
    assert exc_info.value.path == "device_token"

    enroll = enroll_envelope("esp32-a1b2c3d4e5f6", ROBOTFILE)
    enroll["device_token"] = "not-allowed-here"
    with pytest.raises(EnvelopeError) as exc_info:
        parse_envelope(json.dumps(enroll).encode(), "dm/v1/enroll")
    assert exc_info.value.path == "device_token"
