"""Device token generation, hashing and verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from sqlalchemy.orm import Session

from app.persistence.models import DeviceCredential


def generate_device_token(token_bytes: int = 32) -> str:
    """Generate a long-lived bearer device token (issued once at enrollment).

    The plaintext is returned only in the accepted enrollment ack; it is not a
    single-use token and is never consumed on first use.
    """
    return secrets.token_urlsafe(token_bytes)


def hash_device_token(token: str) -> str:
    """Tokens are stored only as SHA-256 hashes, never plaintext."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_device_token(session: Session, device_id, token: str) -> bool:
    credential = session.get(DeviceCredential, device_id)
    if credential is None:
        return False
    return hmac.compare_digest(credential.token_hash, hash_device_token(token))
