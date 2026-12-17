"""Operator identity and audit-actor helpers shared by API modules."""

from __future__ import annotations

from typing import Any

from app.config import Settings


def sanitize_principal(value: str | None) -> str:
    """Normalize an audit actor to printable, bounded text."""
    if not value:
        return "operator"
    cleaned = "".join(ch for ch in str(value) if ch.isprintable()).strip()
    return cleaned[:128] or "operator"


def operator_identity(request: Any, settings: Settings) -> str:
    """Resolve the audit actor from app auth or a trusted gateway header.

    Client-supplied headers such as X-Operator-Id are never trusted. The
    authenticated Basic username wins when app authentication is enabled; a
    configured gateway-overwritten header is used only when app auth is off.
    """
    authenticated = getattr(request.state, "authenticated_operator", None)
    if settings.api_auth_enabled and authenticated:
        return sanitize_principal(str(authenticated))
    trusted_header = settings.authenticated_operator_header.strip()
    raw_principal = request.headers.get(trusted_header) if trusted_header else None
    return sanitize_principal(raw_principal)
