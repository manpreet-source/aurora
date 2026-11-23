"""documents tables. Vectors live on the chunk row (JSON float list, tagged with provider/model/dim/version)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class DocumentsDocument(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "documents_document"

    title: Mapped[str] = mapped_column()
    collection: Mapped[str] = mapped_column(default="default")
    status: Mapped[str] = mapped_column(default="queued")
    content_type: Mapped[str] = mapped_column(default="text/plain")
    doc_class: Mapped[str] = mapped_column(default="unknown")
    sha256: Mapped[str] = mapped_column(default="")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(default=None)
    reject_reason: Mapped[str | None] = mapped_column(default=None)
    embedding_model: Mapped[str | None] = mapped_column(default=None)
    embedding_neural: Mapped[bool | None] = mapped_column(Boolean, default=None)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID] = mapped_column()
    upload_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    raw_text: Mapped[str | None] = mapped_column(Text, default=None)  # text-ingest source, kept for reingest
    chunk_chars: Mapped[int] = mapped_column(Integer, default=1200)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=150)

    __table_args__ = (Index("ix_documents_document_sha", "tenant_id", "sha256"),
                      Index("ix_documents_document_coll", "tenant_id", "collection"))


class DocumentsChunk(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "documents_chunk"

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents_document.id"), index=True)
    collection: Mapped[str] = mapped_column(default="default")
    idx: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    text_hash: Mapped[str] = mapped_column()
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer, default=None)
    embedding: Mapped[list[Any]] = mapped_column(JSON, default=list)
    embedding_provider: Mapped[str | None] = mapped_column(default=None)
    embedding_model: Mapped[str | None] = mapped_column(default=None)
    embedding_dim: Mapped[int | None] = mapped_column(Integer, default=None)
    embedding_version: Mapped[str | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_documents_chunk_doc_idx", "tenant_id", "document_id", "idx"),)
