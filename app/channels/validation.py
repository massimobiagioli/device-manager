"""Strict payload validation against RobotFile field/parameter definitions."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.descriptor.models import FieldDefinition


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    path: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "path": self.path}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _type_matches(field_type: str, value: Any) -> bool:
    if field_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if field_type == "number":
        return _is_number(value)
    if field_type == "boolean":
        return isinstance(value, bool)
    if field_type == "string":
        return isinstance(value, str)
    if field_type == "enum":
        return isinstance(value, (str, int, float, bool)) or value is None
    return False


def _enum_matches(values: tuple[Any, ...], value: Any) -> bool:
    return any(type(value) is type(allowed) and value == allowed for allowed in values)


def validate_fields(
    fields: tuple[FieldDefinition, ...],
    payload: Any,
    *,
    path_prefix: str = "payload",
) -> tuple[dict[str, Any], list[ValidationIssue]]:
    """Validate a strict object payload against field definitions.

    Returns the validated mapping (only when no issues) and the ordered list of
    issues. Extra fields, missing required fields, wrong types and constraint
    violations are all reported with a stable path.
    """
    issues: list[ValidationIssue] = []
    if not isinstance(payload, Mapping):
        return {}, [
            ValidationIssue(
                "invalid_type",
                f"`{path_prefix}` must be an object",
                path_prefix,
            )
        ]

    definitions = {field.key: field for field in fields}
    for key in payload:
        if key not in definitions:
            issues.append(
                ValidationIssue(
                    "unknown_field",
                    f"Unknown field `{key}`",
                    f"{path_prefix}.{key}",
                )
            )

    validated: dict[str, Any] = {}
    for field in fields:
        path = f"{path_prefix}.{field.key}"
        if field.key not in payload:
            if field.required:
                issues.append(ValidationIssue("missing_field", f"`{path}` is required", path))
            continue
        value = payload[field.key]
        if not _type_matches(field.type, value):
            issues.append(
                ValidationIssue(
                    "invalid_type",
                    f"`{path}` must be of type {field.type}",
                    path,
                )
            )
            continue
        if field.type == "enum" and not _enum_matches(field.values, value):
            allowed = ", ".join(str(item) for item in field.values)
            issues.append(
                ValidationIssue(
                    "invalid_enum",
                    f"`{path}` must be one of: {allowed}",
                    path,
                )
            )
            continue
        if field.type in ("integer", "number"):
            if field.min_value is not None and value < field.min_value:
                issues.append(
                    ValidationIssue(
                        "out_of_range",
                        f"`{path}` must be >= {field.min_value}",
                        path,
                    )
                )
                continue
            if field.max_value is not None and value > field.max_value:
                issues.append(
                    ValidationIssue(
                        "out_of_range",
                        f"`{path}` must be <= {field.max_value}",
                        path,
                    )
                )
                continue
        if field.type == "string":
            if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in value) or "\x7f" in value:
                issues.append(
                    ValidationIssue(
                        "invalid_value",
                        f"`{path}` contains control characters",
                        path,
                    )
                )
                continue
            if field.min_length is not None and len(value) < field.min_length:
                issues.append(
                    ValidationIssue(
                        "invalid_length",
                        f"`{path}` must be at least {field.min_length} characters",
                        path,
                    )
                )
                continue
            if field.max_length is not None and len(value) > field.max_length:
                issues.append(
                    ValidationIssue(
                        "invalid_length",
                        f"`{path}` must be at most {field.max_length} characters",
                        path,
                    )
                )
                continue
        validated[field.key] = value
    return (validated if not issues else {}), issues
