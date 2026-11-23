"""knowledge_graph tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, Float, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class KgEntity(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "kg_entity"

    name: Mapped[str] = mapped_column(String(200))
    name_key: Mapped[str] = mapped_column(String(200))  # normalised name for de-duplication / search
    type: Mapped[str] = mapped_column(String(60), default="concept", index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    aliases: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="asserted", index=True)
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    properties: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    extraction_method: Mapped[str] = mapped_column(String(16), default="manual")
    confidence: Mapped[float | None] = mapped_column(Float, default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_kg_entity_key", "tenant_id", "type", "name_key"),)


class KgRelationship(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "kg_relationship"

    source_id: Mapped[uuid.UUID] = mapped_column(index=True)
    target_id: Mapped[uuid.UUID] = mapped_column(index=True)
    type: Mapped[str] = mapped_column(String(60), index=True)
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    status: Mapped[str] = mapped_column(String(16), default="asserted")
    extraction_method: Mapped[str] = mapped_column(String(16), default="manual")
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
