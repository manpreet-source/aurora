"""cognitive contract: OBSERVABLE cognitive functions from real records. Nothing here implies consciousness, sentience or
understanding. No raw chain of thought is ever stored or returned (summaries only)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema

NO_CONSCIOUSNESS_STATEMENT = (
    "AURORA's cognitive functions are statistical measurements over its own logged outputs and human/benchmark "
    "judgements. They do not indicate consciousness, sentience, self-awareness, or understanding."
)


class CapabilityAssessment(Schema):
    area: str  # eval suite category, agent key, or tool name
    evidence_count: int
    accuracy: float | None  # None when no graded evidence
    avg_confidence: float | None
    calibration_gap: float | None  # avg_confidence - accuracy when both exist
    source: str  # eval_bench | collab_feedback | agent_analytics


class SelfAssessmentOut(Schema):
    generated_at: datetime
    assessments: list[CapabilityAssessment]
    limits: list[str]  # known limitations (e.g. "only the deterministic fallback model has answered")
    data_sources: list[str]
    empty: bool
    statement: str = NO_CONSCIOUSNESS_STATEMENT


class UncertaintyIn(RequestSchema):
    question: str = Field(default="", max_length=4000)
    answer: str = Field(min_length=1, max_length=20_000)
    samples: list[str] = Field(default_factory=list, max_length=10)  # optional extra sampled answers for agreement
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)  # memory/document ids supporting the answer


class UncertaintyOut(Schema):
    uncertainty: float  # 0 (low) .. 1 (high); heuristic, labelled
    method: str  # e.g. "heuristic-v1: sample agreement + evidence coverage + hedging"
    signals: dict[str, float | None]
    calibrated: bool  # True only if mapped through a calibration curve fitted on real graded records (n given)
    calibration_n: int = 0
    explanation: str


class ReliabilityBin(Schema):
    lower: float
    upper: float
    count: int
    mean_confidence: float | None
    accuracy: float | None


class CalibrationOut(Schema):
    n: int  # number of graded records with a stated confidence
    ece: float | None  # None when n < min_samples
    brier: float | None
    bins: list[ReliabilityBin]
    min_samples: int
    sources: dict[str, int]  # {"eval_items": k, "feedback": m}
    note: str  # "no graded records yet" when empty


class KnowledgeLimitIn(RequestSchema):
    query: str = Field(min_length=1, max_length=2000)


class KnowledgeLimitOut(Schema):
    query: str
    memory_hits: int
    document_hits: int
    best_score: float | None
    top_sources: list[dict[str, Any]]
    verdict: str  # covered | partial | not_covered | unknown (unknown = retrieval unavailable)
    gaps: list[str]
    explanation: str


class TraceSummaryIn(RequestSchema):
    run_id: uuid.UUID | None = None  # agent run
    task_id: uuid.UUID | None = None


class TraceSummaryOut(Schema):
    source: str  # agent_run | task
    ref_id: uuid.UUID
    steps: list[dict[str, Any]]  # [{index, actor, action, outcome}] derived from stored messages/steps
    summary: str
    raw_reasoning_included: bool = False  # always False


class RecognisedError(Schema):
    id: str
    source: str  # task | tool_execution | agent_run | eval_item
    ref_id: str
    category: str
    description: str
    occurred_at: datetime


class ResearchEntryCreate(RequestSchema):
    title: str = Field(min_length=1, max_length=200)
    area: str = Field(pattern="^(bci|neural_interface|cognitive_modelling|other)$")
    summary: str = Field(min_length=1, max_length=4000)
    references: list[str] = Field(default_factory=list, max_length=30)


class ResearchEntryOut(Schema):
    id: uuid.UUID
    title: str
    area: str
    summary: str
    references: list[str]
    maturity: str = "experimental"  # always; registry entries are literature/ideas, no hardware support exists
    hardware_claims: bool = False  # always False
    created_by: uuid.UUID
    created_at: datetime
