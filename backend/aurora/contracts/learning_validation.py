"""learning_validation contract: knowledge validation pipeline + train/validation/test leakage control."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class CandidateStatus(StrEnum):
    accepted = "accepted"
    rejected = "rejected"
    needs_review = "needs_review"  # borderline: goes to collab review queue
    superseded = "superseded"


class RetentionStatus(StrEnum):
    keep = "keep"
    review_by = "review_by"
    expire = "expire"


class CandidateIn(RequestSchema):
    """A piece of knowledge proposed for learning. Content is untrusted data: scanned before anything else."""

    content: str = Field(min_length=1, max_length=20_000)
    source_type: str = Field(pattern="^(url|paper|document|upload|tool|model|user)$")
    source_ref: str | None = Field(default=None, max_length=1000)
    license: str | None = Field(default=None, max_length=200)  # None = unknown => rejected unless policy allows unknown
    reliability: float | None = Field(default=None, ge=0, le=1)
    published_date: datetime | None = None
    topic: str = Field(default="", max_length=200)


class ScoreBreakdown(Schema):
    source: float
    licence: float
    reliability: float
    freshness: float
    total: float  # weighted, 0..1 (weights in the policy; all rule-based and documented)


class CandidateOut(Schema):
    id: uuid.UUID
    status: CandidateStatus
    reasons: list[str]  # always non-empty for rejected/needs_review
    scores: ScoreBreakdown
    retention: RetentionStatus
    retention_until: datetime | None
    conflicts_with: list[uuid.UUID]  # memory record ids found in conflict (evidence links), see consolidation
    memory_record_id: uuid.UUID | None = None  # set only when accepted and stored (unverified unless source-verified)
    scan_verdict: str
    source_type: str
    source_ref: str | None
    license: str | None
    content_sha256: str
    created_by: uuid.UUID
    created_at: datetime


class ValidationPolicyOut(Schema):
    licence_allowlist: list[str]
    allow_unknown_licence: bool
    min_total_score: float
    review_band: float  # candidates within this distance below the threshold go to review instead of rejection
    source_weights: dict[str, float]
    freshness_half_life_days: int
    retention_days_by_source: dict[str, int | None]


class ValidationPolicyIn(RequestSchema):
    licence_allowlist: list[str] | None = None
    allow_unknown_licence: bool | None = None
    min_total_score: float | None = Field(default=None, ge=0, le=1)
    review_band: float | None = Field(default=None, ge=0, le=0.5)
    freshness_half_life_days: int | None = Field(default=None, ge=1, le=3650)


class DatasetItem(RequestSchema):
    id: str = Field(max_length=120)
    text: str = Field(max_length=20_000)
    split: str | None = Field(default=None, pattern="^(train|validation|test)$")
    label: str | None = None


class SplitIn(RequestSchema):
    items: list[DatasetItem] = Field(min_length=3, max_length=50_000)
    ratios: tuple[float, float, float] = (0.7, 0.15, 0.15)
    seed: int = 0
    group_key: str | None = None  # items sharing the key stay in one split (prevents leakage via near-copies)


class LeakageIn(RequestSchema):
    items: list[DatasetItem] = Field(min_length=2, max_length=50_000)  # each needs `split`
    eval_reference_ids: list[str] = Field(default_factory=list)  # benchmark item ids / dataset names to guard
    near_dup_threshold: float = Field(default=0.9, ge=0.5, le=1.0)


class LeakageFinding(Schema):
    kind: str  # exact_duplicate | near_duplicate | eval_overlap | missing_split
    item_a: str
    item_b: str | None = None
    splits: list[str]
    similarity: float | None = None


class LeakageReport(Schema):
    """Cross-module result type (training and eval_bench consume it)."""

    ok: bool
    counts: dict[str, int]
    findings: list[LeakageFinding]
    method: str  # normalised-hash exact + char-shingle Jaccard near-duplicate (documented limits)


class SplitOut(Schema):
    train: list[str]
    validation: list[str]
    test: list[str]
    leakage: LeakageReport
    seed: int


class ValidationStatsOut(Schema):
    total: int
    by_status: dict[str, int]
    top_reject_reasons: list[dict[str, Any]]
