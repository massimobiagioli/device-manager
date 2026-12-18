from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.descriptor import (
    MAX_ROBOTFILE_BYTES,
    RobotFileError,
    canonical_hash,
    canonical_json,
    canonical_yaml,
    normalize_robotfile_yaml,
    parse_robotfile,
    parse_robotfile_yaml,
    validate_document,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "robotfiles"
VALID_PATH = FIXTURES / "valid_example.yaml"

INVALID_CASES = [
    ("invalid_bad_schema.yaml", "unsupported_schema", "robotfile"),
    ("invalid_bad_semver.yaml", "invalid_robotfile", "firmware_version"),
    ("invalid_bool_required.yaml", "invalid_robotfile", "channels[0].fields[0].required"),
    ("invalid_channel_direction.yaml", "invalid_robotfile", "channels[0].direction"),
    ("invalid_command_bad_name.yaml", "invalid_robotfile", "commands[0].name"),
    ("invalid_custom_tag.yaml", "invalid_robotfile", "$"),
    ("invalid_duplicate_channel.yaml", "invalid_robotfile", "channels[1].name"),
    ("invalid_duplicate_command.yaml", "invalid_robotfile", "commands[1].name"),
    ("invalid_duplicate_field_key.yaml", "invalid_robotfile", "channels[0].fields[1].key"),
    ("invalid_duplicate_key.yaml", "invalid_robotfile", "name"),
    ("invalid_duplicate_nested_key.yaml", "invalid_robotfile", "channels[0].fields[0].unit"),
    ("invalid_duplicate_param.yaml", "invalid_robotfile", "commands[0].params[1].name"),
    ("invalid_empty_channels.yaml", "invalid_robotfile", "channels"),
    ("invalid_enum_duplicate.yaml", "invalid_robotfile", "channels[1].fields[0].values[1]"),
    ("invalid_enum_values.yaml", "invalid_robotfile", "channels[1].fields[0].values"),
    ("invalid_field_range.yaml", "invalid_robotfile", "channels[0].fields[0].max"),
    ("invalid_field_type.yaml", "invalid_robotfile", "channels[0].fields[0].type"),
    ("invalid_field_unknown_key.yaml", "invalid_robotfile", "channels[0].fields[0].nonsense"),
    ("invalid_heartbeat_range.yaml", "invalid_robotfile", "heartbeat_interval_s"),
    ("invalid_integer_min_float.yaml", "invalid_robotfile", "channels[0].fields[0].min"),
    ("invalid_missing_name.yaml", "invalid_robotfile", "name"),
    ("invalid_missing_robotfile_params.yaml", "invalid_robotfile", "commands[1].params"),
    ("invalid_nan.yaml", "invalid_robotfile", "channels[0].fields[0].min"),
    ("invalid_non_string_key.yaml", "invalid_robotfile", "$"),
    ("invalid_qos.yaml", "invalid_robotfile", "channels[0].qos"),
    ("invalid_string_length.yaml", "invalid_robotfile", "channels[1].fields[1].max_length"),
    ("invalid_timeout_range.yaml", "invalid_robotfile", "commands[0].timeout_s"),
    ("invalid_unknown_hardware.yaml", "invalid_robotfile", "hardware"),
    ("invalid_unknown_nested_key.yaml", "invalid_robotfile", "channels[0].unexpected"),
    ("invalid_unknown_top_key.yaml", "invalid_robotfile", "extra_top_level"),
]


def test_valid_example_parses_matches_reference_and_canonical_shape() -> None:
    example_text = (ROOT / "examples" / "robotfile.example.yaml").read_text(encoding="utf-8")
    fixture_text = VALID_PATH.read_text(encoding="utf-8")
    assert example_text == fixture_text

    descriptor = parse_robotfile_yaml(example_text)
    assert descriptor.schema_version == "1"
    assert descriptor.name == "greenhouse-thermostat"
    assert descriptor.hardware == "esp32"
    assert descriptor.firmware_version == "1.0.0"
    assert descriptor.heartbeat_interval_s == 30
    assert [channel.name for channel in descriptor.channels] == ["telemetry", "events"]
    assert [command.name for command in descriptor.commands] == ["set_relay", "read_sensor"]
    # YAML 1.2: unquoted `on` stays a string, not a YAML 1.1 boolean.
    assert descriptor.command("set_relay").params[0].key == "on"
    assert descriptor.content_hash == canonical_hash(descriptor.canonical)
    assert len(descriptor.content_hash) == 64
    assert "name: on" in descriptor.raw_source


def test_canonical_hash_ignores_formatting_comments_and_key_order() -> None:
    original = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8"))
    reformatted = parse_robotfile_yaml(
        "# comment\n\n" + VALID_PATH.read_text(encoding="utf-8").replace("qos: 1", "qos: 1\n")
    )
    assert reformatted.content_hash == original.content_hash

    reversed_document = dict(reversed(list(original.canonical.items())))
    reordered = validate_document(reversed_document)
    assert reordered.content_hash == original.content_hash


def test_defaults_are_normalized_for_hash() -> None:
    document = {
        "robotfile": "1",
        "name": "default-edge",
        "hardware": "rpi_pico",
        "firmware_version": "1.2.3-beta.1+build.5",
        "heartbeat_interval_s": 15,
        "channels": [
            {
                "name": "telemetry",
                "direction": "uplink",
                "qos": 0,
                "fields": [{"key": "value", "type": "integer", "min": 0, "max": 10}],
            }
        ],
        "commands": [{"name": "ping", "params": []}],
    }
    descriptor = validate_document(document)
    assert descriptor.firmware_version == "1.2.3-beta.1+build.5"
    assert descriptor.channels[0].fields[0].required is False
    assert descriptor.commands[0].timeout_s == 10
    assert descriptor.commands[0].params == ()

    explicit = {
        **document,
        "channels": [
            {
                "name": "telemetry",
                "direction": "uplink",
                "qos": 0,
                "fields": [
                    {
                        "key": "value",
                        "type": "integer",
                        "min": 0,
                        "max": 10,
                        "required": False,
                    }
                ],
            }
        ],
        "commands": [{"name": "ping", "timeout_s": 10, "params": []}],
    }
    assert validate_document(explicit).content_hash == descriptor.content_hash


@pytest.mark.parametrize(("filename", "expected_code", "expected_path"), INVALID_CASES)
def test_invalid_robotfile_matrix(filename: str, expected_code: str, expected_path: str) -> None:
    text = (FIXTURES / filename).read_text(encoding="utf-8")
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(text)
    error = exc_info.value
    payload = error.to_dict()
    assert set(payload) == {"code", "message", "path"}
    assert payload["code"] == expected_code
    assert payload["path"] == expected_path
    assert payload["message"]
    json.dumps(payload)


def test_size_limit_for_yaml_and_mapping() -> None:
    huge_yaml = "robotfile: '1'\nname: huge\n# " + ("x" * (MAX_ROBOTFILE_BYTES + 10))
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(huge_yaml)
    assert exc_info.value.path == "$"
    assert "size limit" in exc_info.value.message

    descriptor = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8"))
    huge_mapping = {**descriptor.canonical, "description": "x" * (MAX_ROBOTFILE_BYTES + 10)}
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile(huge_mapping)
    assert exc_info.value.path == "$"
    assert "size limit" in exc_info.value.message


@pytest.mark.parametrize("value", [None, 42, [], "just a string", ""])
def test_non_mapping_inputs_are_rejected(value) -> None:
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile(value)
    assert exc_info.value.code == "invalid_robotfile"


def test_malformed_yaml_is_safe_and_reported_without_echoing_secrets() -> None:
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml("robotfile: [unclosed")
    assert exc_info.value.path == "$"
    assert exc_info.value.code == "invalid_robotfile"
    assert "Invalid YAML" in exc_info.value.message


def test_field_type_constraints_matrix() -> None:
    base = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8")).canonical

    def invalid_channel_field(field: dict) -> RobotFileError:
        document = {
            **base,
            "channels": [
                {
                    "name": "telemetry",
                    "direction": "uplink",
                    "qos": 1,
                    "fields": [field],
                }
            ],
        }
        with pytest.raises(RobotFileError) as exc_info:
            validate_document(document)
        return exc_info.value

    assert invalid_channel_field({"key": "x", "type": "boolean", "min": 1}).path.endswith(".min")
    assert invalid_channel_field({"key": "x", "type": "string", "min": 1}).path.endswith(".min")
    assert invalid_channel_field({"key": "x", "type": "string", "max_length": 0}).path.endswith(
        ".max_length"
    )
    assert invalid_channel_field({"key": "x", "type": "enum", "values": [None]}).path.endswith(
        "values[0]"
    )
    assert invalid_channel_field({"key": "x", "type": "integer", "max": 1.5}).path.endswith(".max")
    assert invalid_channel_field({"key": "x", "type": "number", "min": "1"}).path.endswith(".min")
    assert invalid_channel_field({"key": "x", "type": "string", "unit": "degC"}).message.endswith(
        "not allowed for type string"
    )


def test_unknown_and_missing_keys_are_strict() -> None:
    base = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8")).canonical
    with pytest.raises(RobotFileError) as exc_info:
        validate_document({**base, "unknown": True})
    assert exc_info.value.path == "unknown"
    with pytest.raises(RobotFileError) as exc_info:
        validate_document(
            {key: value for key, value in base.items() if key != "heartbeat_interval_s"}
        )
    assert exc_info.value.path == "heartbeat_interval_s"
    assert "required" in exc_info.value.message


def test_anchors_and_aliases_are_rejected() -> None:
    valid = VALID_PATH.read_text(encoding="utf-8")
    anchored = valid.replace("name: greenhouse-thermostat", "name: &device greenhouse-thermostat")
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(anchored)
    assert exc_info.value.path == "$"
    assert "anchors" in exc_info.value.message

    aliased = anchored.replace("hardware: esp32", "hardware: esp32\nfirmware_alias: *device")
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(aliased)
    assert exc_info.value.path == "$"


def test_yaml_12_scalar_resolution_has_no_boolean_or_leading_zero_tricks() -> None:
    valid = VALID_PATH.read_text(encoding="utf-8")
    for replacement in ("required: yes", "required: on"):
        with pytest.raises(RobotFileError) as exc_info:
            parse_robotfile_yaml(valid.replace("required: true", replacement, 1))
        assert exc_info.value.path == "channels[0].fields[0].required"

    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(valid.replace("heartbeat_interval_s: 30", "heartbeat_interval_s: 01"))
    assert exc_info.value.path == "heartbeat_interval_s"
    assert "integer" in exc_info.value.message

    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(valid.replace("qos: 1", "qos: on", 1))
    assert exc_info.value.path == "channels[0].qos"


def test_invalid_utf8_nul_and_control_characters_are_rejected() -> None:
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile(b"\xff\xfe\x00")
    assert exc_info.value.path == "$"
    assert "UTF-8" in exc_info.value.message

    valid = VALID_PATH.read_text(encoding="utf-8")
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(valid + "\n# \x00 bad")
    assert exc_info.value.path == "$"
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(
            valid.replace("name: greenhouse-thermostat", 'name: "greenhouse\\u0007bad"')
        )
    assert exc_info.value.path == "name"
    assert "control" in exc_info.value.message


def test_deep_yaml_nesting_is_capped() -> None:
    deep = "[" * 25 + "0" + "]" * 25
    text = "robotfile: '1'\nname: deep\nnested: " + deep
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(text)
    assert exc_info.value.path == "$"
    assert "nesting depth" in exc_info.value.message


def test_size_limit_boundary_just_below_and_above() -> None:
    valid = (ROOT / "examples" / "robotfile.example.yaml").read_text(encoding="utf-8")
    current_size = len(valid.encode("utf-8"))
    just_below = valid + "# " + ("x" * (MAX_ROBOTFILE_BYTES - current_size - 2))
    assert len(just_below.encode("utf-8")) <= MAX_ROBOTFILE_BYTES
    assert parse_robotfile_yaml(just_below).name == "greenhouse-thermostat"

    above = just_below + "x"
    assert len(above.encode("utf-8")) > MAX_ROBOTFILE_BYTES
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile_yaml(above)
    assert exc_info.value.path == "$"
    assert "size limit" in exc_info.value.message


def test_mapping_robotfiles_are_stored_as_yaml() -> None:
    original = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8"))
    descriptor = parse_robotfile(original.canonical)
    assert not descriptor.raw_source.lstrip().startswith(("{", "["))
    assert "name: greenhouse-thermostat" in descriptor.raw_source
    assert "channels:" in descriptor.raw_source
    reparsed = parse_robotfile_yaml(descriptor.raw_source)
    assert reparsed.canonical == descriptor.canonical
    assert reparsed.content_hash == descriptor.content_hash == original.content_hash


def test_json_text_robotfile_is_rejected_and_legacy_json_normalizes_to_yaml() -> None:
    original = parse_robotfile_yaml(VALID_PATH.read_text(encoding="utf-8"))
    legacy_json = canonical_json(original.canonical)
    with pytest.raises(RobotFileError) as exc_info:
        parse_robotfile(legacy_json)
    assert exc_info.value.code == "invalid_robotfile"
    assert exc_info.value.path == "$"
    assert "YAML format, not JSON" in exc_info.value.message

    normalized = normalize_robotfile_yaml(legacy_json)
    assert not normalized.lstrip().startswith(("{", "["))
    assert normalized == canonical_yaml(original.canonical)
    reparsed = parse_robotfile_yaml(normalized)
    assert reparsed.canonical == original.canonical
    assert reparsed.content_hash == original.content_hash
    assert normalize_robotfile_yaml(original.raw_source) == original.raw_source


def test_hardware_code_accepts_catalog_style_values() -> None:
    text = VALID_PATH.read_text(encoding="utf-8").replace("hardware: esp32", "hardware: ESP32_2018")
    descriptor = parse_robotfile_yaml(text)
    assert descriptor.hardware == "ESP32_2018"
