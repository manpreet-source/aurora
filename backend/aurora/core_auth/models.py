"""core_auth tables: tenants, users, sessions (refresh-token families), refresh tokens, login attempts."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..clock import utcnow
from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class Tenant(Base, IdMixin, TimestampMixin):
    __tablename__ = "core_auth_tenant"

    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class User(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "core_auth_user"

    # Email is globally unique (login takes only an email); stored lower-cased.
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(120))
    roles: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(default=None)
    password_changed_at: Mapped[datetime | None] = mapped_column(default=None)


class AuthSession(Base, IdMixin, TimestampMixin, TenantMixin):
    """One login = one session = one refresh-token family."""

    __tablename__ = "core_auth_session"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core_auth_user.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None] = mapped_column(default=None)
    revoked_reason: Mapped[str | None] = mapped_column(String(64), default=None)
    last_refreshed_at: Mapped[datetime | None] = mapped_column(default=None)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    user_agent: Mapped[str | None] = mapped_column(String(255), default=None)


class RefreshToken(Base, IdMixin, TimestampMixin, TenantMixin):
    """Only the SHA-256 of the opaque token is stored. `rotated_at` set => token was consumed."""

    __tablename__ = "core_auth_refresh_token"

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core_auth_session.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    rotated_at: Mapped[datetime | None] = mapped_column(default=None)


class LoginAttempt(Base, IdMixin):
    """Failed-login log for throttling (pre-authentication, so not tenant-scoped)."""

    __tablename__ = "core_auth_login_attempt"
    __table_args__ = (Index("ix_core_auth_login_attempt_key", "email", "ip", "created_at"),)

    email: Mapped[str] = mapped_column(String(320))
    ip: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class UserMfa(Base, IdMixin, TimestampMixin, TenantMixin):
    """TOTP enrolment (one row per user). Inactive until the first code is verified (`enabled`)."""

    __tablename__ = "core_auth_user_mfa"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core_auth_user.id", ondelete="CASCADE"), unique=True)
    secret_enc: Mapped[str] = mapped_column(Text)  # Fernet token; the secret is only returned once, at enrolment
    enabled: Mapped[bool] = mapped_column(default=False)
    enrolled_at: Mapped[datetime | None] = mapped_column(default=None)
    last_used_step: Mapped[int] = mapped_column(default=0)  # TOTP replay guard
    # [{"salt": hex, "hash": hex, "used": bool}] - only salted PBKDF2 hashes of recovery codes are stored
    recovery: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)


class PasswordResetToken(Base, IdMixin, TimestampMixin, TenantMixin):
    """Only the SHA-256 of the opaque reset token is stored; single use; short expiry."""

    __tablename__ = "core_auth_password_reset"
    __table_args__ = (Index("ix_core_auth_password_reset_user", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core_auth_user.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None] = mapped_column(default=None)
