"""Messaging payload validation errors."""

from __future__ import annotations

from typing import Any


class EnvelopeError(ValueError):
    """Malformed envelope or payload that cannot be processed as a device message."""

    def __init__(
        self,
        message: str,
        *,
        path: str = "$",
        code: str = "invalid_payload",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = path

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "path": self.path}
