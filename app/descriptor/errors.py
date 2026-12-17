"""Descriptor validation errors (machine-readable, with JSON path)."""

from __future__ import annotations

from typing import Any


class RobotFileError(ValueError):
    """A RobotFile or envelope payload violated the RobotFile v1 contract."""

    default_code = "invalid_robotfile"

    def __init__(
        self,
        message: str,
        *,
        path: str = "$",
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code or self.default_code
        self.message = message
        self.path = path

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "path": self.path}


class UnsupportedSchemaError(RobotFileError):
    """The RobotFile schema version is not supported by this server."""

    default_code = "unsupported_schema"
