"""RobotFile v1 parser, validator and canonical content hash."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from typing import Any

import yaml

from .errors import RobotFileError, UnsupportedSchemaError
from .models import Channel, Command, FieldDefinition, RobotFile

MAX_ROBOTFILE_BYTES = 64 * 1024
SCHEMA_VERSION = "1"

TOP_LEVEL_KEYS = {
    "robotfile",
    "name",
    "description",
    "hardware",
    "firmware_version",
    "heartbeat_interval_s",
    "channels",
    "commands",
}
REQUIRED_TOP_LEVEL_KEYS = (
    "robotfile",
    "name",
    "hardware",
    "firmware_version",
    "heartbeat_interval_s",
    "channels",
    "commands",
)
CHANNEL_KEYS = {"name", "direction", "qos", "fields"}
COMMAND_KEYS = {"name", "description", "timeout_s", "params"}
FIELD_KEYS = {
    "key",
    "type",
    "required",
    "unit",
    "min",
    "max",
    "min_length",
    "max_length",
    "values",
}
PARAM_KEYS = {
    "name",
    "type",
    "required",
    "min",
    "max",
    "min_length",
    "max_length",
    "values",
}
HARDWARE_VALUES = {"esp32", "rpi_pico"}
HARDWARE_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
SCALAR_TYPES = {"string", "integer", "number", "boolean", "enum"}

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
CHANNEL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
FIELD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
HARDWARE_UID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


MAX_YAML_DEPTH = 20
MAX_YAML_NODES = 5000


class Yaml12SafeLoader(yaml.SafeLoader):
    """Safe YAML 1.2 loader: no custom tags, anchors, aliases or YAML 1.1 quirks."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise RobotFileError("YAML anchors and aliases are not allowed", path="$")
        event = self.peek_event()
        if getattr(event, "anchor", None) is not None:
            raise RobotFileError("YAML anchors and aliases are not allowed", path="$")
        return super().compose_node(parent, index)


# YAML 1.2 core schema resolution: no 01 octal, no yes/no/on/off booleans,
# no implicit timestamps. Anything else stays a plain string and is rejected by
# the strict schema where a typed scalar is required.
Yaml12SafeLoader.yaml_implicit_resolvers = {}
Yaml12SafeLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)
Yaml12SafeLoader.add_implicit_resolver(
    "tag:yaml.org,2002:null",
    re.compile(r"^(?:~|null|Null|NULL|)$"),
    ["~", "n", "N", ""],
)
Yaml12SafeLoader.add_implicit_resolver(
    "tag:yaml.org,2002:int",
    re.compile(r"^[-+]?(?:0|[1-9][0-9]*)$"),
    list("-+0123456789"),
)
Yaml12SafeLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(
        r"^(?:[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|[-+]?[0-9]+[eE][-+]?[0-9]+)$"
    ),
    list("-+0123456789."),
)


def canonical_json(document: Any) -> str:
    """Return a deterministic JSON representation used only for content hashing."""
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_yaml(document: Any) -> str:
    """Return a deterministic YAML 1.2-compatible representation (RobotFile format)."""
    return yaml.safe_dump(
        document,
        sort_keys=True,
        allow_unicode=True,
        default_flow_style=False,
        width=1000,
    )


def normalize_robotfile_yaml(raw: str) -> str:
    """Ensure stored RobotFile sources are YAML, converting legacy JSON rows."""
    if raw.lstrip().startswith(("{", "[")):
        return canonical_yaml(_load_yaml(raw))
    return raw


def canonical_hash(document: Any) -> str:
    return hashlib.sha256(canonical_json(document).encode("utf-8")).hexdigest()


def _path(parent: str, key: str) -> str:
    if parent in ("", "$"):
        return key
    return f"{parent}.{key}"


def _error(message: str, path: str) -> RobotFileError:
    return RobotFileError(message, path=path)


def _convert_node(
    loader: Yaml12SafeLoader,
    node: yaml.Node,
    path: str,
    *,
    depth: int = 0,
    counter: list[int] | None = None,
) -> Any:
    if counter is None:
        counter = [0]
    counter[0] += 1
    if counter[0] > MAX_YAML_NODES:
        raise _error(f"RobotFile exceeds the {MAX_YAML_NODES} node limit", "$")
    if depth > MAX_YAML_DEPTH:
        raise _error(f"RobotFile exceeds the nesting depth limit of {MAX_YAML_DEPTH}", "$")
    if isinstance(node, yaml.MappingNode):
        mapping: dict[str, Any] = {}
        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                raise _error("Mapping keys must be strings", path)
            key = loader.construct_object(key_node, deep=True)
            if not isinstance(key, str):
                raise _error(
                    f"Mapping keys must be strings (got {type(key).__name__})",
                    path,
                )
            child_path = _path(path, key)
            if key in mapping:
                raise _error(f"Duplicate key '{key}'", child_path)
            mapping[key] = _convert_node(
                loader, value_node, child_path, depth=depth + 1, counter=counter
            )
        return mapping
    if isinstance(node, yaml.SequenceNode):
        return [
            _convert_node(loader, item, f"{path}[{index}]", depth=depth + 1, counter=counter)
            for index, item in enumerate(node.value)
        ]
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_object(node, deep=True)
    raise _error("Unsupported YAML node", path)


def _load_yaml(text: str) -> Any:
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text):
        raise _error("Invalid YAML: control characters are not allowed", "$")
    loader = Yaml12SafeLoader(text)
    try:
        node = loader.get_single_node()
        if node is None:
            return None
        return _convert_node(loader, node, "$")
    except RobotFileError:
        raise
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        mark = getattr(exc, "problem_mark", None)
        location = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise _error(f"Invalid YAML{location}: {problem}", "$") from exc
    finally:
        loader.dispose()


def _require_mapping(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _error(f"`{path}` must be a mapping", path)
    return dict(value)


def _check_allowed_keys(mapping: Mapping[str, Any], allowed: set[str], base: str) -> None:
    for key in mapping:
        if not isinstance(key, str):
            raise _error("Mapping keys must be strings", base)
        if key not in allowed:
            raise _error(f"Unknown field `{key}`", _path(base, key))


def _require_keys(mapping: Mapping[str, Any], keys: tuple[str, ...], base: str) -> None:
    for key in keys:
        if key not in mapping:
            raise _error(f"`{_path(base, key)}` is required", _path(base, key))


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_str(
    value: Any, path: str, *, min_len: int | None = None, max_len: int | None = None
) -> str:
    if not isinstance(value, str):
        raise _error(f"`{path}` must be a string", path)
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value) or "\x7f" in value:
        raise _error(f"`{path}` contains control characters", path)
    if min_len is not None and len(value) < min_len:
        raise _error(f"`{path}` must be at least {min_len} characters", path)
    if max_len is not None and len(value) > max_len:
        raise _error(f"`{path}` must be at most {max_len} characters", path)
    return value


def _check_int_range(value: Any, path: str, minimum: int, maximum: int) -> int:
    if not _is_int(value):
        raise _error(f"`{path}` must be an integer", path)
    if value < minimum or value > maximum:
        raise _error(f"`{path}` must be between {minimum} and {maximum}", path)
    return value


def _validate_scalar_constraints(
    mapping: Mapping[str, Any],
    base: str,
    *,
    key_field: str,
    allowed_keys: set[str],
) -> dict[str, Any]:
    _check_allowed_keys(mapping, allowed_keys, base)
    _require_keys(mapping, (key_field, "type"), base)

    key_path = _path(base, key_field)
    raw_key = mapping[key_field]
    if not isinstance(raw_key, str) or not FIELD_NAME_RE.match(raw_key):
        raise _error(
            f"`{key_path}` must match {FIELD_NAME_RE.pattern}",
            key_path,
        )

    type_path = _path(base, "type")
    field_type = mapping["type"]
    if not isinstance(field_type, str) or field_type not in SCALAR_TYPES:
        raise _error(
            f"`{type_path}` must be one of: {', '.join(sorted(SCALAR_TYPES))}",
            type_path,
        )

    required_path = _path(base, "required")
    required = mapping.get("required", False)
    if not isinstance(required, bool):
        raise _error(f"`{required_path}` must be a boolean", required_path)

    normalized: dict[str, Any] = {key_field: raw_key, "type": field_type, "required": required}

    if "unit" in mapping:
        unit_path = _path(base, "unit")
        normalized["unit"] = _check_str(mapping["unit"], unit_path, min_len=1, max_len=32)

    if field_type in ("integer", "number"):
        for unsupported in ("min_length", "max_length", "values"):
            if unsupported in mapping:
                path = _path(base, unsupported)
                raise _error(f"`{path}` is not allowed for type {field_type}", path)
        min_value = mapping.get("min")
        max_value = mapping.get("max")
        if "min" in mapping:
            path = _path(base, "min")
            if field_type == "integer":
                if not _is_int(min_value):
                    raise _error(f"`{path}` must be an integer", path)
            elif not _is_number(min_value):
                raise _error(f"`{path}` must be a number", path)
            normalized["min"] = min_value
        if "max" in mapping:
            path = _path(base, "max")
            if field_type == "integer":
                if not _is_int(max_value):
                    raise _error(f"`{path}` must be an integer", path)
            elif not _is_number(max_value):
                raise _error(f"`{path}` must be a number", path)
            normalized["max"] = max_value
        if "min" in normalized and "max" in normalized and normalized["min"] > normalized["max"]:
            path = _path(base, "max")
            raise _error(f"`{path}` must be greater than or equal to `min`", path)
    elif field_type == "string":
        for unsupported in ("min", "max", "values", "unit"):
            if unsupported in mapping:
                path = _path(base, unsupported)
                raise _error(f"`{path}` is not allowed for type string", path)
        min_length = mapping.get("min_length")
        max_length = mapping.get("max_length")
        if "min_length" in mapping:
            path = _path(base, "min_length")
            if not _is_int(min_length) or min_length < 0:
                raise _error(f"`{path}` must be a non-negative integer", path)
            normalized["min_length"] = min_length
        if "max_length" in mapping:
            path = _path(base, "max_length")
            if not _is_int(max_length) or max_length < 1:
                raise _error(f"`{path}` must be a positive integer", path)
            normalized["max_length"] = max_length
        if (
            "min_length" in normalized
            and "max_length" in normalized
            and normalized["min_length"] > normalized["max_length"]
        ):
            path = _path(base, "max_length")
            raise _error(
                f"`{path}` must be greater than or equal to `min_length`",
                path,
            )
    elif field_type == "boolean":
        for unsupported in ("min", "max", "min_length", "max_length", "values", "unit"):
            if unsupported in mapping:
                path = _path(base, unsupported)
                raise _error(f"`{path}` is not allowed for type boolean", path)
    else:  # enum
        for unsupported in ("min", "max", "min_length", "max_length", "unit"):
            if unsupported in mapping:
                path = _path(base, unsupported)
                raise _error(f"`{path}` is not allowed for type enum", path)
        values_path = _path(base, "values")
        if "values" not in mapping:
            raise _error(f"`{values_path}` is required", values_path)
        values = mapping["values"]
        if not isinstance(values, list) or not (1 <= len(values) <= 64):
            raise _error(f"`{values_path}` must be a list with 1 to 64 entries", values_path)
        normalized_values: list[Any] = []
        seen: set[tuple[type, Any]] = set()
        for index, value in enumerate(values):
            item_path = f"{values_path}[{index}]"
            if isinstance(value, bool):
                pass
            elif isinstance(value, int):
                pass
            elif isinstance(value, float):
                if not math.isfinite(value):
                    raise _error(f"`{item_path}` must be finite", item_path)
            elif isinstance(value, str):
                if len(value) > 64:
                    raise _error(f"`{item_path}` must be at most 64 characters", item_path)
                if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value) or "\x7f" in value:
                    raise _error(f"`{item_path}` contains control characters", item_path)
            else:
                raise _error(
                    f"`{item_path}` must be a string, number or boolean",
                    item_path,
                )
            dedupe = (type(value), value)
            if dedupe in seen:
                raise _error(f"Duplicate enum value at `{item_path}`", item_path)
            seen.add(dedupe)
            normalized_values.append(value)
        normalized["values"] = normalized_values

    return normalized


def _validate_field(mapping: Any, base: str) -> tuple[dict[str, Any], FieldDefinition]:
    obj = _require_mapping(mapping, base)
    normalized = _validate_scalar_constraints(obj, base, key_field="key", allowed_keys=FIELD_KEYS)
    definition = FieldDefinition(
        key=normalized["key"],
        type=normalized["type"],
        required=normalized["required"],
        unit=normalized.get("unit"),
        min_value=normalized.get("min"),
        max_value=normalized.get("max"),
        min_length=normalized.get("min_length"),
        max_length=normalized.get("max_length"),
        values=tuple(normalized.get("values", ())),
    )
    return normalized, definition


def _validate_param(mapping: Any, base: str) -> tuple[dict[str, Any], FieldDefinition]:
    obj = _require_mapping(mapping, base)
    normalized = _validate_scalar_constraints(obj, base, key_field="name", allowed_keys=PARAM_KEYS)
    definition = FieldDefinition(
        key=normalized["name"],
        type=normalized["type"],
        required=normalized["required"],
        min_value=normalized.get("min"),
        max_value=normalized.get("max"),
        min_length=normalized.get("min_length"),
        max_length=normalized.get("max_length"),
        values=tuple(normalized.get("values", ())),
    )
    return normalized, definition


def _validate_channels(
    value: Any, base: str = "channels"
) -> tuple[list[dict], tuple[Channel, ...]]:
    if not isinstance(value, list) or not (1 <= len(value) <= 16):
        raise _error(f"`{base}` must be a list with 1 to 16 entries", base)
    normalized_channels: list[dict[str, Any]] = []
    channels: list[Channel] = []
    seen_names: set[str] = set()
    for index, item in enumerate(value):
        channel_path = f"{base}[{index}]"
        obj = _require_mapping(item, channel_path)
        _check_allowed_keys(obj, CHANNEL_KEYS, channel_path)
        _require_keys(obj, ("name", "direction", "qos", "fields"), channel_path)

        name_path = _path(channel_path, "name")
        name = obj["name"]
        if not isinstance(name, str) or not CHANNEL_NAME_RE.match(name):
            raise _error(f"`{name_path}` must match {CHANNEL_NAME_RE.pattern}", name_path)
        if name in seen_names:
            raise _error(f"Duplicate channel name `{name}`", name_path)
        seen_names.add(name)

        direction_path = _path(channel_path, "direction")
        if obj["direction"] != "uplink":
            raise _error(f"`{direction_path}` must be 'uplink' in v1", direction_path)

        qos_path = _path(channel_path, "qos")
        qos = obj["qos"]
        if not _is_int(qos) or qos not in (0, 1):
            raise _error(f"`{qos_path}` must be 0 or 1", qos_path)

        fields_path = _path(channel_path, "fields")
        fields = obj["fields"]
        if not isinstance(fields, list) or not (1 <= len(fields) <= 64):
            raise _error(f"`{fields_path}` must be a list with 1 to 64 entries", fields_path)
        normalized_fields: list[dict[str, Any]] = []
        field_defs: list[FieldDefinition] = []
        seen_fields: set[str] = set()
        for field_index, field in enumerate(fields):
            field_path = f"{fields_path}[{field_index}]"
            normalized_field, definition = _validate_field(field, field_path)
            if definition.key in seen_fields:
                key_path = _path(field_path, "key")
                raise _error(f"Duplicate field key `{definition.key}`", key_path)
            seen_fields.add(definition.key)
            normalized_fields.append(normalized_field)
            field_defs.append(definition)

        normalized_channels.append(
            {
                "name": name,
                "direction": obj["direction"],
                "qos": qos,
                "fields": normalized_fields,
            }
        )
        channels.append(
            Channel(
                name=name,
                direction=obj["direction"],
                qos=qos,
                fields=tuple(field_defs),
            )
        )
    return normalized_channels, tuple(channels)


def _validate_commands(
    value: Any, base: str = "commands"
) -> tuple[list[dict], tuple[Command, ...]]:
    if not isinstance(value, list) or not (0 <= len(value) <= 32):
        raise _error(f"`{base}` must be a list with 0 to 32 entries", base)
    normalized_commands: list[dict[str, Any]] = []
    commands: list[Command] = []
    seen_names: set[str] = set()
    for index, item in enumerate(value):
        command_path = f"{base}[{index}]"
        obj = _require_mapping(item, command_path)
        _check_allowed_keys(obj, COMMAND_KEYS, command_path)
        _require_keys(obj, ("name", "params"), command_path)

        name_path = _path(command_path, "name")
        name = obj["name"]
        if not isinstance(name, str) or not CHANNEL_NAME_RE.match(name):
            raise _error(f"`{name_path}` must match {CHANNEL_NAME_RE.pattern}", name_path)
        if name in seen_names:
            raise _error(f"Duplicate command name `{name}`", name_path)
        seen_names.add(name)

        normalized_command: dict[str, Any] = {"name": name}
        if "description" in obj:
            description_path = _path(command_path, "description")
            normalized_command["description"] = _check_str(
                obj["description"], description_path, max_len=512
            )

        timeout_path = _path(command_path, "timeout_s")
        timeout_s = _check_int_range(obj.get("timeout_s", 10), timeout_path, 1, 300)
        normalized_command["timeout_s"] = timeout_s

        params_path = _path(command_path, "params")
        params = obj["params"]
        if not isinstance(params, list) or not (0 <= len(params) <= 64):
            raise _error(f"`{params_path}` must be a list with 0 to 64 entries", params_path)
        normalized_params: list[dict[str, Any]] = []
        param_defs: list[FieldDefinition] = []
        seen_params: set[str] = set()
        for param_index, param in enumerate(params):
            param_path = f"{params_path}[{param_index}]"
            normalized_param, definition = _validate_param(param, param_path)
            if definition.key in seen_params:
                key_path = _path(param_path, "name")
                raise _error(f"Duplicate param name `{definition.key}`", key_path)
            seen_params.add(definition.key)
            normalized_params.append(normalized_param)
            param_defs.append(definition)
        normalized_command["params"] = normalized_params

        normalized_commands.append(normalized_command)
        commands.append(
            Command(
                name=name,
                description=normalized_command.get("description"),
                timeout_s=timeout_s,
                params=tuple(param_defs),
            )
        )
    return normalized_commands, tuple(commands)


def validate_document(document: Any, *, raw_source: str = "") -> RobotFile:
    """Validate an already parsed RobotFile document and compute its hash."""
    if not isinstance(document, Mapping):
        raise _error("RobotFile must be a mapping", "$")
    doc = dict(document)

    _require_keys(doc, ("robotfile",), "$")
    schema_path = "robotfile"
    schema = doc["robotfile"]
    if not isinstance(schema, str):
        raise _error(f"`{schema_path}` must be a string", schema_path)
    if schema != SCHEMA_VERSION:
        raise UnsupportedSchemaError(
            f"Unsupported RobotFile schema version `{schema}`; expected `{SCHEMA_VERSION}`",
            path=schema_path,
        )

    _check_allowed_keys(doc, TOP_LEVEL_KEYS, "$")
    _require_keys(doc, REQUIRED_TOP_LEVEL_KEYS, "$")

    name = _check_str(doc["name"], "name")
    if not SLUG_RE.match(name):
        raise _error(f"`name` must match {SLUG_RE.pattern}", "name")

    description: str | None = None
    if "description" in doc:
        description = _check_str(doc["description"], "description", max_len=512)

    hardware_path = "hardware"
    hardware = doc["hardware"]
    if not isinstance(hardware, str) or not HARDWARE_CODE_RE.fullmatch(hardware):
        raise _error(
            "`hardware` must be a hardware code (2-64 letters, digits, underscores or hyphens)",
            hardware_path,
        )

    firmware_path = "firmware_version"
    firmware_version = doc["firmware_version"]
    if not isinstance(firmware_version, str) or not SEMVER_RE.match(firmware_version):
        raise _error(
            f"`{firmware_path}` must be a SemVer MAJOR.MINOR.PATCH version",
            firmware_path,
        )

    heartbeat_path = "heartbeat_interval_s"
    heartbeat_interval_s = _check_int_range(doc["heartbeat_interval_s"], heartbeat_path, 5, 600)

    normalized_channels, channels = _validate_channels(doc["channels"])
    normalized_commands, commands = _validate_commands(doc["commands"])

    normalized: dict[str, Any] = {
        "robotfile": SCHEMA_VERSION,
        "name": name,
        "hardware": hardware,
        "firmware_version": firmware_version,
        "heartbeat_interval_s": heartbeat_interval_s,
        "channels": normalized_channels,
        "commands": normalized_commands,
    }
    if description is not None:
        normalized["description"] = description

    content_hash = canonical_hash(normalized)
    source = raw_source or canonical_yaml(normalized)

    return RobotFile(
        schema_version=SCHEMA_VERSION,
        name=name,
        description=description,
        hardware=hardware,
        firmware_version=firmware_version,
        heartbeat_interval_s=heartbeat_interval_s,
        channels=channels,
        commands=commands,
        canonical=normalized,
        content_hash=content_hash,
        raw_source=source,
    )


def parse_robotfile(
    value: Any,
    *,
    max_bytes: int = MAX_ROBOTFILE_BYTES,
    raw_text: str | None = None,
) -> RobotFile:
    """Parse YAML text (or a parsed JSON payload object) into a RobotFile v1.

    RobotFiles are stored and downloaded as YAML; object payloads received over
    the JSON protocol are serialized to YAML for the stored source.
    """
    if isinstance(value, (bytes, bytearray)):
        raw_bytes = bytes(value)
        if len(raw_bytes) > max_bytes:
            raise _error(
                f"RobotFile exceeds the {max_bytes} byte size limit (got {len(raw_bytes)} bytes)",
                "$",
            )
        try:
            value = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _error("RobotFile must be valid UTF-8", "$") from exc

    if isinstance(value, str):
        size = len(value.encode("utf-8"))
        if size > max_bytes:
            raise _error(
                f"RobotFile exceeds the {max_bytes} byte size limit (got {size} bytes)",
                "$",
            )
        if value.lstrip().startswith(("{", "[")):
            raise _error("RobotFile must be in YAML format, not JSON", "$")
        document = _load_yaml(value)
        source = value
    elif isinstance(value, Mapping):
        try:
            serialized = canonical_yaml(value)
        except (TypeError, ValueError, yaml.YAMLError) as exc:
            raise _error("RobotFile contains values that are not valid YAML", "$") from exc
        size = len(serialized.encode("utf-8"))
        if size > max_bytes:
            raise _error(
                f"RobotFile exceeds the {max_bytes} byte size limit (got {size} bytes)",
                "$",
            )
        document = dict(value)
        source = raw_text
    else:
        raise _error("RobotFile must be a YAML string or mapping", "$")

    return validate_document(document, raw_source=source)


def parse_robotfile_yaml(text: str, *, max_bytes: int = MAX_ROBOTFILE_BYTES) -> RobotFile:
    return parse_robotfile(text, max_bytes=max_bytes)
