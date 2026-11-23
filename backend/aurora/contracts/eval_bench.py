"""eval_bench contract: benchmark suites, runner (scores only from EXECUTED items), baselines, regression gate."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from .common import RequestSchema, Schema


class SuiteCategory(StrEnum):
    reasoning = "reasoning"
    math = "math"
    coding = "coding"  # executed ONLY through the sandbox contract
    retrieval = "retrieval"
    tool_use = "tool_use"
    long_horizon = "long_horizon"
    error_recovery = "error_recovery"


class CheckerKind(StrEnum):
    exact = "exact"
    numeric = "numeric"  # abs/rel tolerance
    regex = "regex"
    contains = "contains"
    unit_tests = "unit_tests"  # sandboxed
    set_match = "set_match"
    tool_trace = "tool_trace"


class RunState(StrEnum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class ItemVerdict(StrEnum):
    passed = "passed"
    failed = "failed"
    error = "error"  # the item could not be executed (model/sandbox unavailable): NOT scored as a pass or a fail
    skipped = "skipped"


# Dataset item format (datasets/evaluation/*.jsonl, one JSON object per line):
#   {"id": str, "suite": str, "version": str, "category": SuiteCategory, "prompt": str,
#    "checker": {"kind": CheckerKind, ...kind-specific fields...}, "expected": any, "licence": "CC0-1.0", "metadata": {}}
class SuiteOut(Schema):
    key: str
    title: str
    category: SuiteCategory
    version: str
    item_count: int
    dataset_path: str  # relative to the datasets dir
    checker_kinds: list[CheckerKind]
    licence: str
    available: bool = True
    unavailable_reason: str | None = None  # e.g. coding suite needs the sandbox module


class EvalRunCreate(RequestSchema):
    suite_keys: list[str] = Field(min_length=1, max_length=20)
    model_id: uuid.UUID | None = None  # None = routing default
    agent_key: str | None = None
    limit_items: int | None = Field(default=None, ge=1, le=10_000)
    seed: int = 0
    label: str = Field(default="", max_length=120)
    timeout_per_item_seconds: float = Field(default=30.0, gt=0, le=300)


class SuiteScore(Schema):
    suite_key: str
    category: SuiteCategory
    total: int
    executed: int  # passed + failed
    passed: int
    failed: int
    errors: int
    score: float | None  # passed / executed; None when executed == 0
    version: str


class EvalRunOut(Schema):
    id: uuid.UUID
    label: str
    state: RunState
    task_id: uuid.UUID | None
    model_label: str | None  # "local-fallback (deterministic, not an LLM)" etc.
    simulated: bool  # True when answered by the deterministic fallback/stub: scores are NOT capability evidence
    scores: list[SuiteScore]
    overall: float | None  # mean of executed suite scores, None when nothing executed
    seed: int
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None
    error: str | None = None


class EvalItemOut(Schema):
    id: uuid.UUID
    run_id: uuid.UUID
    suite_key: str
    item_id: str
    verdict: ItemVerdict
    expected: Any = None
    actual: str | None = None
    detail: str = ""
    latency_ms: float | None = None
    tokens: int | None = None


class CompareRunsIn(RequestSchema):
    run_a: uuid.UUID
    run_b: uuid.UUID


class SuiteDelta(Schema):
    suite_key: str
    score_a: float | None
    score_b: float | None
    delta: float | None
    regressed_items: list[str]
    improved_items: list[str]


class CompareRunsOut(Schema):
    run_a: uuid.UUID
    run_b: uuid.UUID
    deltas: list[SuiteDelta]
    comparable: bool  # False when suite versions/seeds differ
    notes: list[str]


class BaselineCreate(RequestSchema):
    run_id: uuid.UUID
    label: str = Field(min_length=1, max_length=120)


class BaselineOut(Schema):
    id: uuid.UUID
    label: str
    run_id: uuid.UUID
    scores: list[SuiteScore]
    simulated: bool
    created_by: uuid.UUID
    created_at: datetime


class GateIn(RequestSchema):
    candidate_run_id: uuid.UUID
    baseline_id: uuid.UUID
    max_regression: float = Field(default=0.02, ge=0, le=1)  # allowed absolute drop per suite
    require_same_versions: bool = True


class GateOut(Schema):
    passed: bool
    verdict: Literal["pass", "fail", "inconclusive"]  # inconclusive: nothing comparable executed
    deltas: list[SuiteDelta]
    reasons: list[str]
