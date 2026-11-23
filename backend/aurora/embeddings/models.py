"""embeddings tables. Vectors are JSON float lists (portable); `pgvector_spec` describes the Postgres-only column."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class EmbeddingsVector(IdMixin, TimestampMixin, TenantMixin, Base):
    """One stored vector per (owner_module, owner_id), tagged with the provider/model/dim/version that produced it."""

    __tablename__ = "embeddings_vector"

    owner_module: Mapped[str] = mapped_column(index=True)  # memory | documents | knowledge_graph
    owner_id: Mapped[str] = mapped_column()  # owner row id as string (no cross-module FK)
    text_hash: Mapped[str] = mapped_column()  # sha256 of the embedded text; the text itself is never copied here
    provider: Mapped[str] = mapped_column()
    model: Mapped[str] = mapped_column()
    dim: Mapped[int] = mapped_column()
    version: Mapped[str] = mapped_column()
    neural: Mapped[bool] = mapped_column(default=False)
    vector: Mapped[list[Any]] = mapped_column(JSON, default=list)

    __table_args__ = (
        UniqueConstraint("tenant_id", "owner_module", "owner_id", name="uq_embeddings_vector_owner"),
        Index("ix_embeddings_vector_model", "tenant_id", "model", "version"),
    )
