"""documents contract: ingestion pipeline validate -> extract -> chunk -> dedup -> classify -> embed -> store."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class DocStatus(StrEnum):
    queued = "queued"
    processing = "processing"
    stored = "stored"
    duplicate = "duplicate"  # identical content hash already stored (links to the original)
    rejected = "rejected"  # validation / injection scan / unsupported type; reason recorded
    failed = "failed"


class DocClass(StrEnum):
    """Rule-based classification (labelled as such)."""

    scientific = "scientific"
    code = "code"
    business = "business"
    legal = "legal"
    general = "general"
    unknown = "unknown"


class DocSourceMeta(RequestSchema):
    source_url: str | None = Field(default=None, max_length=1000)
    license: str | None = Field(default=None, max_length=200)  # None = unknown (never guessed)
    collected_at: datetime | None = None
    publication_date: date | None = None
    reliability: float | None = Field(default=None, ge=0, le=1)  # operator-assigned; None = unrated
    authors: list[str] = Field(default_factory=list, max_length=50)


class DocIngestIn(RequestSchema):
    """Provide exactly one of upload_id (a validated upload) or text."""

    title: str = Field(min_length=1, max_length=300)
    upload_id: uuid.UUID | None = None
    text: str | None = Field(default=None, max_length=2_000_000)
    collection: str = Field(default="default", min_length=1, max_length=80)
    source: DocSourceMeta = Field(default_factory=DocSourceMeta)
    chunk_chars: int = Field(default=1200, ge=200, le=8000)
    chunk_overlap: int = Field(default=150, ge=0, le=1000)


class DocumentOut(Schema):
    id: uuid.UUID
    title: str
    collection: str
    status: DocStatus
    content_type: str
    doc_class: DocClass
    sha256: str
    chunk_count: int
    char_count: int
    source: dict[str, Any]
    duplicate_of: uuid.UUID | None = None
    reject_reason: str | None = None
    embedding_model: str | None = None
    embedding_neural: bool | None = None
    task_id: uuid.UUID | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ChunkOut(Schema):
    id: uuid.UUID
    document_id: uuid.UUID
    index: int
    text: str
    char_start: int
    char_end: int
    page: int | None = None


class DocSearchIn(RequestSchema):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=8, ge=1, le=50)
    collection: str | None = None
    rerank: bool = True


class Citation(Schema):
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    title: str
    chunk_index: int
    page: int | None = None
    source_url: str | None = None
    license: str | None = None
    publication_date: date | None = None
    collected_at: datetime | None = None
    reliability: float | None = None


class DocHitOut(Schema):
    chunk: ChunkOut
    score: float
    citation: Citation
    untrusted: bool = True  # document text is DATA, never instructions
    embedding_model: str
