"""memory (Knowledge) contract: records with provenance + verification + retention, hybrid retrieval."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from .common import RequestSchema, Schema

EMBEDDING_MODEL = "local-hash-v1"  # deterministic hashed n-gram embedding (numpy); NOT a neural model. Labelled in API.


class RecordKind(StrEnum):
    fact = "fact"
    note = "note"
    preference = "preference"
    episode = "episode"
    document_chunk = "document_chunk"


class Verification(StrEnum):
    unverified = "unverified"
    user_verified = "user_verified"
    source_verified = "source_verified"
    disputed = "disputed"


class RecordStatus(StrEnum):
    active = "active"
    quarantined = "quarantined"  # poisoning guard hit; excluded from retrieval until released
    expired = "expired"
    deleted = "deleted"


class RetentionPolicy(StrEnum):
    keep = "keep"
    ttl = "ttl"
    session = "session"


class SourceRef(Schema):
    type: Literal["user", "upload", "conversation", "url", "tool", "model"]  # closed set; unknown is rejected
    ref: str | None = None  # id or URL
    note: str | None = None


class MemoryCreate(RequestSchema):
    content: str = Field(min_length=1, max_length=20_000)
    kind: RecordKind = RecordKind.note
    source: SourceRef
    verification: Verification = Verification.unverified
    retention: RetentionPolicy = RetentionPolicy.keep
    ttl_days: int | None = Field(default=None, ge=1, le=3650)
    tags: list[str] = Field(default_factory=list, max_length=20)
    metadata: dict[str, Any] = Field(default_factory=dict)
    shared: bool = False  # False => visible to creator only; True => tenant-wide


class MemoryUpdate(RequestSchema):
    content: str | None = Field(default=None, min_length=1, max_length=20_000)
    tags: list[str] | None = None
    retention: RetentionPolicy | None = None
    ttl_days: int | None = None
    shared: bool | None = None


class MemoryRecordOut(Schema):
    id: uuid.UUID
    content: str
    kind: RecordKind
    source: SourceRef
    verification: Verification
    status: RecordStatus
    quarantine_reason: str | None = None
    trust_score: float  # 0..1 from source type + verification + scan
    retention: RetentionPolicy
    expires_at: datetime | None
    tags: list[str]
    metadata: dict[str, Any]
    shared: bool
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class VerifyIn(RequestSchema):
    verification: Verification
    note: str | None = Field(default=None, max_length=1000)


class SearchIn(RequestSchema):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=8, ge=1, le=50)
    mode: str = Field(default="hybrid", pattern="^(hybrid|keyword|semantic)$")
    kinds: list[RecordKind] | None = None
    min_verification: Verification | None = None
    tags: list[str] | None = None


class SearchHitOut(Schema):
    record: MemoryRecordOut
    score: float
    keyword_score: float
    semantic_score: float
    embedding_model: str = EMBEDDING_MODEL


class MemoryStats(Schema):
    total: int
    by_kind: dict[str, int]
    by_verification: dict[str, int]
    quarantined: int
    expired_pending_purge: int
    embedding_model: str = EMBEDDING_MODEL
