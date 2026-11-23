"""Identifier helpers. All primary keys are UUIDv4."""

from __future__ import annotations

import secrets
import uuid

from .errors import ValidationFailed


def new_id() -> uuid.UUID:
    return uuid.uuid4()


def parse_id(value: str | uuid.UUID, field: str = "id") -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationFailed(f"Invalid UUID for '{field}'", details={"field": field}) from exc


def new_token(nbytes: int = 32) -> str:
    """URL-safe random token (refresh tokens, CSRF, share links)."""
    return secrets.token_urlsafe(nbytes)
