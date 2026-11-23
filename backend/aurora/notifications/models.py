"""notifications tables (Postgres-portable: UUID ids, tenant mixin, generic JSON)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class NotificationRow(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "notifications_item"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_notifications_item_dedupe"),
        Index("ix_notifications_item_user_read", "tenant_id", "user_id", "read_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="info")
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(500), default=None)
    source_module: Mapped[str | None] = mapped_column(String(64), default=None)
    source_ref: Mapped[str | None] = mapped_column(String(200), default=None)
    dedupe_key: Mapped[str | None] = mapped_column(String(400), default=None)
    read_at: Mapped[datetime | None] = mapped_column(default=None)


class NotificationPreference(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "notifications_preference"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_notifications_pref_user"),)

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    channels: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    min_severity: Mapped[str] = mapped_column(String(16), default="info")


class NotificationWebhook(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "notifications_webhook"

    url: Mapped[str] = mapped_column(String(500))
    secret_enc: Mapped[str] = mapped_column(Text)  # Fernet token; never returned by the API
    kinds: Mapped[list[str]] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    last_status: Mapped[str | None] = mapped_column(String(24), default=None)
    last_attempt_at: Mapped[datetime | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)


class NotificationCursor(Base, IdMixin, TimestampMixin, TenantMixin):
    """Audit-log tail position per tenant (Phase 1 modules emit audit events, not registry events)."""

    __tablename__ = "notifications_cursor"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_notifications_cursor_tenant"),)

    last_seq: Mapped[int] = mapped_column(Integer, default=0)
