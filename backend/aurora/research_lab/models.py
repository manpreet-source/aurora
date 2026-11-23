"""research_lab tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class ResearchProject(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_lab_project"

    title: Mapped[str] = mapped_column(String(200))
    objective: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(120), default="")
    methodology: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    tags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class ResearchPaper(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_lab_paper"

    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(String(500))
    authors: Mapped[list[Any]] = mapped_column(JSON, default=list)
    abstract: Mapped[str] = mapped_column(Text, default="")
    published_date: Mapped[date | None] = mapped_column(Date, default=None)
    doi: Mapped[str | None] = mapped_column(String(200), default=None)
    url: Mapped[str | None] = mapped_column(String(1000), default=None)
    venue: Mapped[str | None] = mapped_column(String(300), default=None)
    license: Mapped[str | None] = mapped_column(String(200), default=None)
    source: Mapped[str | None] = mapped_column(String(32), default=None)
    external_id: Mapped[str | None] = mapped_column(String(300), default=None)
    attribution: Mapped[str] = mapped_column(Text, default="")
    retrieved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    added_by: Mapped[uuid.UUID] = mapped_column()


class ResearchCitation(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_lab_citation"

    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    citing_paper_id: Mapped[uuid.UUID] = mapped_column(index=True)
    cited_paper_id: Mapped[uuid.UUID] = mapped_column(index=True)
    context: Mapped[str | None] = mapped_column(Text, default=None)


class ResearchNote(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_lab_note"

    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    paper_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    hypothesis_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    body: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column()


class ResearchHypothesis(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_lab_hypothesis"

    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    statement: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(24), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    rationale: Mapped[str] = mapped_column(Text, default="")
    source_paper_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    generated_by_agent: Mapped[str | None] = mapped_column(String(120), default=None)
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status_history: Mapped[list[Any]] = mapped_column(JSON, default=list)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID] = mapped_column()
