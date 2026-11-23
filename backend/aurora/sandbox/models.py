"""sandbox tables (Postgres-portable: UUID ids, tenant mixin, JSON)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class SandboxRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "sandbox_run"
    purpose: Mapped[str] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(index=True)
    backend: Mapped[str] = mapped_column()
    isolation: Mapped[str] = mapped_column()
    code_sha256: Mapped[str] = mapped_column()
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # SandboxResult dump (logs truncated to 64 KB)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    __table_args__ = (Index("ix_sandbox_run_tenant_created", "tenant_id", "created_at"),)


class SandboxArtifact(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "sandbox_artifact"
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column()
    size: Mapped[int] = mapped_column()
    sha256: Mapped[str] = mapped_column()
    content_type: Mapped[str] = mapped_column()
    rel_path: Mapped[str] = mapped_column()  # relative to <data_dir>/sandbox_artifacts
    __table_args__ = (UniqueConstraint("run_id", "name", name="uq_sandbox_artifact_name"),)
