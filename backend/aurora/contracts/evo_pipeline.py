"""evo_pipeline contract: improvement pipeline as an explicit state machine with gates. Proposals derive from REAL failures.

Hard rules: only `prompt`, `config`, `routing` candidates are deployable (via evo_release after approval). `code`
candidates may reach the SANDBOX only, never a deployment. Security policies/permissions/approval mechanisms can never be
the target of a candidate. The proposer can never approve their own proposal (separation of duties, enforced in service).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class Stage(StrEnum):
    observation = "observation"
    diagnosis = "diagnosis"
    proposal = "proposal"
    experiment = "experiment"
    benchmark = "benchmark"
    security_review = "security_review"
    approval = "approval"
    deployment = "deployment"
    monitoring = "monitoring"
    # terminal
    rejected = "rejected"
    rolled_back = "rolled_back"
    completed = "completed"


# stage -> allowed next stages (service enforces; anything else is 409). Each forward step has a GATE (see GATES).
STAGE_TRANSITIONS: dict[Stage, frozenset[Stage]] = {
    Stage.observation: frozenset({Stage.diagnosis, Stage.rejected}),
    Stage.diagnosis: frozenset({Stage.proposal, Stage.rejected}),
    Stage.proposal: frozenset({Stage.experiment, Stage.rejected}),
    Stage.experiment: frozenset({Stage.benchmark, Stage.rejected}),
    Stage.benchmark: frozenset({Stage.security_review, Stage.rejected}),
    Stage.security_review: frozenset({Stage.approval, Stage.rejected}),
    Stage.approval: frozenset({Stage.deployment, Stage.rejected}),
    Stage.deployment: frozenset({Stage.monitoring, Stage.rolled_back}),
    Stage.monitoring: frozenset({Stage.completed, Stage.rolled_back}),
    Stage.rejected: frozenset(),
    Stage.rolled_back: frozenset(),
    Stage.completed: frozenset(),
}
GATES: dict[Stage, str] = {  # target stage -> what must be recorded before entering it
    Stage.diagnosis: "at least one real observation linked",
    Stage.proposal: "diagnosis text + candidate kind in {prompt,config,routing,code}",
    Stage.experiment: "baseline eval run id recorded",
    Stage.benchmark: "experiment run recorded (sandbox run for code candidates)",
    Stage.security_review: "candidate eval run id + passing regression gate",
    Stage.approval: "security review recorded with no blocking findings",
    Stage.deployment: "bound security approval decided by someone other than the proposer (done via evo_release)",
    Stage.monitoring: "release active",
}


class CandidateKind(StrEnum):
    prompt = "prompt"
    config = "config"
    routing = "routing"
    code = "code"  # sandbox-only; never deployable


DEPLOYABLE_KINDS = frozenset({CandidateKind.prompt, CandidateKind.config, CandidateKind.routing})


class ObservationSource(StrEnum):
    failed_task = "failed_task"
    tool_failure = "tool_failure"
    low_eval_score = "low_eval_score"
    agent_failure = "agent_failure"
    human_feedback = "human_feedback"


class ObservationOut(Schema):
    id: uuid.UUID
    source: ObservationSource
    ref_module: str
    ref_id: str  # real record id (task id, tool execution id, eval run id, ...)
    summary: str
    severity: str  # info | low | medium | high
    proposal_id: uuid.UUID | None = None
    created_at: datetime


class ScanIn(RequestSchema):
    since_hours: int = Field(default=168, ge=1, le=24 * 90)
    min_eval_score: float = Field(default=0.6, ge=0, le=1)


class ScanOut(Schema):
    created: int
    skipped_existing: int
    observations: list[ObservationOut]


class ProposalCreate(RequestSchema):
    title: str = Field(min_length=1, max_length=200)
    observation_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)  # no proposal without a real observation
    diagnosis: str = Field(min_length=10, max_length=8000)
    kind: CandidateKind
    target: str = Field(max_length=120)  # e.g. agent:researcher.system_prompt | routing.policy | gateway.default_temperature
    change: dict[str, Any]  # candidate value(s); validated against the target's schema by the module
    rationale: str = Field(default="", max_length=4000)


class ProposalOut(Schema):
    id: uuid.UUID
    title: str
    stage: Stage
    kind: CandidateKind
    target: str
    change: dict[str, Any]
    diagnosis: str
    rationale: str
    observation_ids: list[uuid.UUID]
    baseline_run_id: uuid.UUID | None = None
    candidate_run_id: uuid.UUID | None = None
    sandbox_run_id: uuid.UUID | None = None  # code candidates
    security_review_id: uuid.UUID | None = None
    approval_id: uuid.UUID | None = None
    release_id: uuid.UUID | None = None
    deployable: bool
    proposed_by: uuid.UUID
    approved_by: uuid.UUID | None = None
    rejection_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class AdvanceIn(RequestSchema):
    to_stage: Stage
    baseline_run_id: uuid.UUID | None = None
    candidate_run_id: uuid.UUID | None = None
    sandbox_run_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=2000)


class ExperimentIn(RequestSchema):
    suite_keys: list[str] = Field(min_length=1, max_length=20)
    limit_items: int | None = Field(default=None, ge=1, le=10_000)


class SecurityReviewIn(RequestSchema):
    verdict: str = Field(pattern="^(pass|fail)$")
    findings: list[str] = Field(default_factory=list, max_length=50)
    notes: str = Field(default="", max_length=4000)


class RejectIn(RequestSchema):
    reason: str = Field(min_length=3, max_length=2000)


class ApproveIn(RequestSchema):
    approval_id: uuid.UUID  # security approval bound to this exact proposal hash; approver != proposer
    note: str | None = Field(default=None, max_length=2000)


class EvidenceOut(Schema):
    proposal_id: uuid.UUID
    observations: list[ObservationOut]
    baseline: dict[str, Any] | None
    candidate: dict[str, Any] | None
    comparison: dict[str, Any] | None  # real eval_bench comparison/gate output
    security_review: dict[str, Any] | None
    sandbox: dict[str, Any] | None
    stage_history: list[dict[str, Any]]
