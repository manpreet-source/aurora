"""Backup records and per-tenant retention policy (Postgres-portable: UUID ids, tenant mixin, JSON)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class BackupRecord(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "backups_backup"

    label: Mapped[str] = mapped_column(default="")
    kind: Mapped[str] = mapped_column(default="sqlite")
    status: Mapped[str] = mapped_column(default="running", index=True)
    encrypted: Mapped[bool] = mapped_column(default=True)
    size_bytes: Mapped[int | None] = mapped_column(default=None)
    sha256: Mapped[str | None] = mapped_column(default=None)
    table_counts: Mapped[dict[str, Any]] = mapped_column(default=dict)
    availability: Mapped[str] = mapped_column(default="available")
    error: Mapped[str | None] = mapped_column(default=None)
    file_name: Mapped[str | None] = mapped_column(default=None)  # relative to the backups dir; never exposed
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    verified_at: Mapped[datetime | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_backups_backup_tenant_created", "tenant_id", "created_at"),)


class BackupRetention(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "backups_retention"

    keep_last: Mapped[int] = mapped_column(default=7)
    keep_days: Mapped[int | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("tenant_id", name="uq_backups_retention_tenant"),)
