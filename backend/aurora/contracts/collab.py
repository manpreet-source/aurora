"""collab contract: hybrid human-AI collaboration. Five modes, enforced through security approvals."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, RiskLevel, Schema


class CollabMode(StrEnum):
    suggest = "suggest"  # 1 AI suggests, human decides. AI never executes.
    research_review = "research_review"  # 2 AI researches, human reviews findings before they are trusted.
    collaborate = "collaborate"  # 3 AI and human iterate on the same artifact; every AI change is a proposal.
    execute_low_risk = "execute_low_risk"  # 4 AI may execute pre-approved LOW-risk actions only (policy decision == allow).
    propose_high_impact = "propose_high_impact"  # 5 AI proposes; execution needs explicit bound approval each time.


class ProposalStatus(StrEnum):
    suggested = "suggested"
    in_review = "in_review"
    approval_pending = "approval_pending"
    approved = "approved"
    rejected = "rejected"
    executed = "executed"
    expired = "expired"
    failed = "failed"


class ModeOut(Schema):
    mode: CollabMode
    label: str
    description: str
    ai_may_execute: bool
    approval_required: bool
    max_risk_for_auto: RiskLevel | None = None


class CollabSettingsOut(Schema):
    default_mode: CollabMode
    per_domain: dict[str, CollabMode] = Field(default_factory=dict)  # domain key -> mode (e.g. "research", "sandbox")


class CollabSettingsIn(RequestSchema):
    default_mode: CollabMode | None = None
    per_domain: dict[str, CollabMode] | None = None


class ProposalCreate(RequestSchema):
    mode: CollabMode | None = None  # None = resolve from settings + domain
    domain: str = Field(default="general", max_length=60)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=4000)
    action: str | None = Field(default=None, max_length=160)  # security action name, e.g. "tool.execute.web_fetch"
    payload: dict[str, Any] = Field(default_factory=dict)
    proposed_by_agent: str | None = None


class ProposalOut(Schema):
    id: uuid.UUID
    mode: CollabMode
    effective_mode: CollabMode  # may be stricter than requested (e.g. mode 4 downgraded to approval)
    domain: str
    title: str
    summary: str
    action: str | None
    payload: dict[str, Any]
    risk_level: RiskLevel
    status: ProposalStatus
    approval_id: uuid.UUID | None = None
    proposed_by: uuid.UUID
    proposed_by_agent: str | None = None
    decided_by: uuid.UUID | None = None
    decision_note: str | None = None
    result: dict[str, Any] | None = None
    created_at: datetime
    decided_at: datetime | None = None


class ProposalDecisionIn(RequestSchema):
    decision: str = Field(pattern="^(approve|reject|modify)$")
    note: str | None = Field(default=None, max_length=2000)
    modified_payload: dict[str, Any] | None = None  # only with `modify`; re-enters approval (new hash)


class FeedbackIn(RequestSchema):
    target_type: str = Field(max_length=40)  # message | agent_run | proposal | research_hypothesis | eval_item | tool_execution
    target_id: str = Field(max_length=80)
    rating: int = Field(ge=-1, le=1)  # -1 bad, 0 neutral, 1 good
    comment: str | None = Field(default=None, max_length=2000)
    labels: list[str] = Field(default_factory=list, max_length=10)
    correctness: bool | None = None  # explicit ground-truth judgement; feeds calibration (cognitive) when set


class FeedbackOut(Schema):
    id: uuid.UUID
    target_type: str
    target_id: str
    rating: int
    comment: str | None
    labels: list[str]
    correctness: bool | None
    created_by: uuid.UUID
    created_at: datetime


class ExpertInputIn(RequestSchema):
    content: str = Field(min_length=1, max_length=20_000)
    domain: str = Field(min_length=1, max_length=80)
    credentials_note: str | None = Field(default=None, max_length=500)  # self-declared, NOT verified by the system
    references: list[str] = Field(default_factory=list, max_length=20)


class ExpertInputOut(Schema):
    id: uuid.UUID
    memory_record_id: uuid.UUID | None  # None when the memory guard quarantined/rejected it
    label: str = "expert_attested"  # stored in memory metadata + tags; NEVER displayed as independently verified
    verification: str  # memory Verification value assigned (never `source_verified`)
    domain: str
    status: str  # stored | quarantined | rejected
    created_at: datetime


class ReviewKind(StrEnum):
    research_finding = "research_finding"
    hypothesis = "hypothesis"
    knowledge_candidate = "knowledge_candidate"
    report = "report"
    discovery_gate = "discovery_gate"
    other = "other"


class ReviewStatus(StrEnum):
    pending = "pending"
    accepted = "accepted"
    rejected = "rejected"
    needs_work = "needs_work"


class ReviewItemOut(Schema):
    id: uuid.UUID
    kind: ReviewKind
    status: ReviewStatus
    title: str
    summary: str
    ref_module: str  # owning module of the reviewed object (e.g. research_lab)
    ref_id: str
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    requested_by: uuid.UUID | None = None
    resolved_by: uuid.UUID | None = None
    resolution_note: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class ReviewResolveIn(RequestSchema):
    outcome: ReviewStatus
    note: str | None = Field(default=None, max_length=2000)
