"""discovery contract: scientific discovery lifecycle orchestrator (task kind `discovery.run`) with human review gates.

A discovery is NEVER claimed without recorded evidence: every finding row links to stored records (papers, experiment
runs, simulation runs). A project ends as `concluded_with_evidence` or `concluded_inconclusive` (the honest default).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class DiscoveryStage(StrEnum):
    domain = "domain"
    question = "question"
    literature = "literature"
    findings = "findings"
    gaps = "gaps"
    hypotheses = "hypotheses"
    design = "design"
    execute = "execute"
    evaluate = "evaluate"
    baseline = "baseline"
    report = "report"
    store = "store"
    follow_up = "follow_up"


STAGE_ORDER: tuple[DiscoveryStage, ...] = tuple(DiscoveryStage)
DEFAULT_REVIEW_GATES: tuple[DiscoveryStage, ...] = (DiscoveryStage.hypotheses, DiscoveryStage.design, DiscoveryStage.report)


class DiscoveryStatus(StrEnum):
    queued = "queued"
    running = "running"
    waiting_review = "waiting_review"
    concluded_with_evidence = "concluded_with_evidence"
    concluded_inconclusive = "concluded_inconclusive"
    failed = "failed"
    cancelled = "cancelled"


class StageStatus(StrEnum):
    pending = "pending"
    running = "running"
    done = "done"
    awaiting_review = "awaiting_review"
    rejected = "rejected"
    skipped = "skipped"
    failed = "failed"


class DiscoveryCreate(RequestSchema):
    domain: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=3, max_length=2000)
    review_gates: list[DiscoveryStage] = Field(default_factory=lambda: list(DEFAULT_REVIEW_GATES))
    source_names: list[str] = Field(default_factory=list)  # research_sources to use; empty = all available
    max_papers: int = Field(default=10, ge=1, le=50)
    simulation_scenario_id: uuid.UUID | None = None
    experiment_executor: str | None = None


class StageOut(Schema):
    stage: DiscoveryStage
    status: StageStatus
    summary: str
    record_refs: list[str]  # ["paper:<id>", "experiment_run:<id>", ...] (must exist)
    started_at: datetime | None
    finished_at: datetime | None


class DiscoveryOut(Schema):
    id: uuid.UUID
    domain: str
    question: str
    status: DiscoveryStatus
    current_stage: DiscoveryStage | None
    review_gates: list[DiscoveryStage]
    project_id: uuid.UUID | None  # research_lab project
    experiment_ids: list[uuid.UUID]
    simulation_run_ids: list[uuid.UUID]
    report_id: uuid.UUID | None
    task_id: uuid.UUID | None
    conclusion: str | None
    simulated_components: list[str]  # e.g. ["model: local fallback", "simulation"] -- shown in UI
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class GateDecisionIn(RequestSchema):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str | None = Field(default=None, max_length=2000)


class FindingOut(Schema):
    id: uuid.UUID
    discovery_id: uuid.UUID
    statement: str
    kind: str  # published_claim | aurora_hypothesis | measured_result | gap
    verification: str  # mirrors research_lab VerificationStatus
    evidence: list[dict[str, Any]]  # at least one for measured_result; hypotheses carry none and are labelled so
    created_at: datetime
