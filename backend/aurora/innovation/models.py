"""innovation tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class InnovationIdea(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "innovation_idea"

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    domain: Mapped[str] = mapped_column(String(120), default="")
    stage: Mapped[str] = mapped_column(String(24), index=True)
    generated_by_agent: Mapped[str | None] = mapped_column(String(120), default=None)
    last_test_passed: Mapped[bool | None] = mapped_column(Boolean, default=None)
    evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    history: Mapped[list[Any]] = mapped_column(JSON, default=list)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    release_record_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class InnovationArtifact(IdMixin, TimestampMixin, TenantMixin, Base):
    """Immutable once created (no update route)."""

    __tablename__ = "innovation_artifact"

    idea_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(200))
    language: Mapped[str | None] = mapped_column(String(32), default=None)
    content: Mapped[str | None] = mapped_column(Text, default=None)  # None when held in the object store
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    object_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID] = mapped_column()


class InnovationRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "innovation_sandbox_run"

    idea_id: Mapped[uuid.UUID] = mapped_column(index=True)
    code_artifact_id: Mapped[uuid.UUID] = mapped_column()
    tests_artifact_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    status: Mapped[str] = mapped_column(String(16))
    tests_passed: Mapped[bool | None] = mapped_column(Boolean, default=None)
    code_sha256: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[uuid.UUID] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class InnovationRelease(IdMixin, TimestampMixin, TenantMixin, Base):
    """A RECORD of human approval. Nothing is deployed."""

    __tablename__ = "innovation_release_record"

    idea_id: Mapped[uuid.UUID] = mapped_column(index=True)
    approved_by: Mapped[uuid.UUID] = mapped_column()
    approval_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    note: Mapped[str] = mapped_column(Text)
    artifact_hashes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
