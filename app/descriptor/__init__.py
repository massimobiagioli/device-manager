"""RobotFile v1 descriptor parsing, validation and hashing."""

from .errors import RobotFileError, UnsupportedSchemaError
from .models import Channel, Command, FieldDefinition, RobotFile
from .parser import (
    MAX_ROBOTFILE_BYTES,
    canonical_hash,
    canonical_json,
    canonical_yaml,
    normalize_robotfile_yaml,
    parse_robotfile,
    parse_robotfile_yaml,
    validate_document,
)

__all__ = [
    "MAX_ROBOTFILE_BYTES",
    "Channel",
    "Command",
    "FieldDefinition",
    "RobotFile",
    "RobotFileError",
    "UnsupportedSchemaError",
    "canonical_hash",
    "canonical_json",
    "canonical_yaml",
    "normalize_robotfile_yaml",
    "parse_robotfile",
    "parse_robotfile_yaml",
    "validate_document",
]
