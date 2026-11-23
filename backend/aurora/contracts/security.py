"""security contract: policy engine, risk levels, approvals, STOP, injection scanner."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, RiskLevel, Schema


class Decision(StrEnum):
    allow = "allow"
    require_approval = "require_approval"
    deny = "deny"


class ApprovalStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    expired = "expired"
    consumed = "consumed"  # an approved approval is single-use


class StopScope(StrEnum):
    all = "all"  # blocks generation, task starts, tool execution
    tasks = "tasks"
    generation = "generation"


class ScanVerdict(StrEnum):
    clean = "clean"
    suspicious = "suspicious"
    blocked = "blocked"


class PolicyOut(Schema):
    id: uuid.UUID
    name: str
    action_pattern: str  # fnmatch on "<resource>.<verb>", e.g. "task.run.*", "memory.write", "provider.*"
    risk_level: RiskLevel
    decision: Decision
    description: str = ""
    enabled: bool = True
    builtin: bool = False
    updated_at: datetime


class PolicyUpdate(RequestSchema):
    risk_level: RiskLevel | None = None
    decision: Decision | None = None
    enabled: bool | None = None
    description: str | None = None


class PolicyCreate(RequestSchema):
    name: str = Field(min_length=2, max_length=80)
    action_pattern: str = Field(min_length=1, max_length=160)
    risk_level: RiskLevel
    decision: Decision
    description: str = ""


class EvaluateIn(RequestSchema):
    action: str
    resource: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class DecisionOut(Schema):
    decision: Decision
    risk_level: RiskLevel
    matched_policy_id: uuid.UUID | None = None
    reasons: list[str]
    approval_id: uuid.UUID | None = None  # set when decision == require_approval


class ApprovalOut(Schema):
    id: uuid.UUID
    action: str
    resource: str | None
    risk_level: RiskLevel
    status: ApprovalStatus
    requested_by: uuid.UUID
    decided_by: uuid.UUID | None = None
    decision_note: str | None = None
    context: dict[str, Any]
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None = None


class ApprovalDecisionIn(RequestSchema):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str | None = Field(default=None, max_length=1000)


class StopIn(RequestSchema):
    scope: StopScope = StopScope.all
    reason: str = Field(min_length=3, max_length=500)


class StopStateOut(Schema):
    active: bool
    scope: StopScope | None = None
    reason: str | None = None
    engaged_by: uuid.UUID | None = None
    engaged_at: datetime | None = None


class ScanIn(RequestSchema):
    text: str = Field(max_length=200_000)
    source: str = "user_input"  # user_input | upload | memory | tool_output | model_output


class Finding(Schema):
    rule: str  # e.g. "instruction_override", "role_hijack", "exfiltration_url", "encoded_payload"
    severity: RiskLevel
    excerpt: str
    offset: int | None = None


class ScanOut(Schema):
    verdict: ScanVerdict
    findings: list[Finding]
    scanner_version: str


class FindingRecordOut(Schema):
    id: uuid.UUID
    source: str
    verdict: ScanVerdict
    rules: list[str]
    severity: RiskLevel
    resource_ref: str | None = None
    created_at: datetime


class SecurityOverview(Schema):
    stop: StopStateOut
    pending_approvals: int
    findings_24h: int
    blocked_24h: int
    risk_counts_24h: dict[str, int]
    policies_enabled: int
