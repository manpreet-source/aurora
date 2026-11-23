"""consolidation contract: memory consolidation, near-duplicate + contradiction detection, freshness, poisoning review."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class ConsolidationKind(StrEnum):
    consolidate = "consolidate"
    dedupe = "dedupe"
    contradictions = "contradictions"
    freshness = "freshness"
    poison_review = "poison_review"
    all = "all"


class RunState(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class RunCreate(RequestSchema):
    kind: ConsolidationKind = ConsolidationKind.all
    dry_run: bool = True  # default is report-only; mutation needs dry_run=false AND memory:manage
    similarity_threshold: float = Field(default=0.92, ge=0.5, le=1.0)


class RunOut(Schema):
    id: uuid.UUID
    kind: ConsolidationKind
    state: RunState
    dry_run: bool
    task_id: uuid.UUID | None
    summary: dict[str, Any]  # real counts: scanned, duplicate_groups, contradictions, expired, flagged
    error: str | None = None
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class DuplicateGroupOut(Schema):
    id: uuid.UUID
    record_ids: list[uuid.UUID]
    similarity: float
    method: str  # hash-exact | embedding-cosine (with the embedding model name)
    status: str  # open | merged | dismissed
    created_at: datetime


class ContradictionOut(Schema):
    id: uuid.UUID
    record_a: uuid.UUID
    record_b: uuid.UUID
    reason: str  # rule that fired (negation, numeric mismatch, ...) -- heuristic, not semantic proof
    evidence: list[dict[str, Any]]  # [{record_id, excerpt}] links
    status: str  # open | resolved | dismissed
    resolution: str | None = None
    created_at: datetime


class ContradictionResolveIn(RequestSchema):
    status: str = Field(pattern="^(resolved|dismissed)$")
    resolution: str = Field(min_length=1, max_length=2000)
    keep_record_id: uuid.UUID | None = None


class DuplicateDecisionIn(RequestSchema):
    action: str = Field(pattern="^(merge|dismiss)$")
    keep_record_id: uuid.UUID | None = None


class PoisonReviewItemOut(Schema):
    id: uuid.UUID
    record_id: uuid.UUID
    reasons: list[str]
    status: str  # pending | released | purged
    created_at: datetime


class PoisonDecisionIn(RequestSchema):
    action: str = Field(pattern="^(release|purge)$")
    note: str | None = Field(default=None, max_length=1000)


class RecordVersionOut(Schema):
    record_id: uuid.UUID
    version: int
    content_sha256: str
    change: str  # created | edited | merged | verification_changed
    created_at: datetime
