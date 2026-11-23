"""evo_release contract: staged release of APPROVED config-level candidates, monitoring, rollback, history.

NEVER modifiable by this module (enforced + tested): security policies, permissions/RBAC, approval mechanisms, STOP,
audit, auth. A candidate cannot replace production without a decided approval from someone other than the proposer.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class ConfigTarget(StrEnum):
    agent_prompt = "agent_prompt"  # target key: agent:<key>.system_prompt (agent_registry new version)
    routing_policy = "routing_policy"  # gateway_routing policy fields
    gateway_defaults = "gateway_defaults"  # default temperature/max_tokens (tenant settings)


# Anything matching these prefixes is refused at validation time AND by the release target plugin.
FORBIDDEN_TARGET_PREFIXES: tuple[str, ...] = (
    "security.", "policy.", "policies.", "rbac.", "permission", "approval", "stop", "audit.", "auth.", "core_auth.",
    "evo_release.", "evo_pipeline.",
)


class ReleaseStatus(StrEnum):
    pending_approval = "pending_approval"
    staged = "staged"  # applied to a canary fraction / first stage
    active = "active"  # fully applied
    monitoring = "monitoring"
    rolled_back = "rolled_back"
    failed = "failed"
    completed = "completed"


class ReleaseCreate(RequestSchema):
    proposal_id: uuid.UUID
    stages: list[int] = Field(default_factory=lambda: [10, 50, 100])  # percent of traffic/agent runs, ascending, ends 100
    approval_id: uuid.UUID  # must be an approved, unconsumed approval bound to this proposal+change


class ReleaseOut(Schema):
    id: uuid.UUID
    proposal_id: uuid.UUID
    target: ConfigTarget
    target_key: str
    status: ReleaseStatus
    stages: list[int]
    current_stage_index: int
    config_version: int
    previous_version: int | None
    change: dict[str, Any]
    approval_id: uuid.UUID
    approved_by: uuid.UUID
    rollback_reason: str | None = None
    auto_rolled_back: bool = False
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class AdvanceStageIn(RequestSchema):
    note: str | None = Field(default=None, max_length=2000)


class RollbackIn(RequestSchema):
    reason: str = Field(min_length=3, max_length=2000)


class MonitorOut(Schema):
    release_id: uuid.UUID
    baseline_metrics: dict[str, float | None]  # from real usage/eval/agent_analytics records before release
    current_metrics: dict[str, float | None]
    samples: int
    regression_detected: bool | None  # None = not enough samples to say
    thresholds: dict[str, float]
    recommendation: str  # continue | hold | rollback | insufficient_data


class ConfigVersionOut(Schema):
    target: ConfigTarget
    target_key: str
    version: int
    value: dict[str, Any]
    release_id: uuid.UUID | None
    active: bool
    created_at: datetime


class DeploymentEventOut(Schema):
    id: uuid.UUID
    release_id: uuid.UUID
    event: str  # staged | advanced | completed | rolled_back | auto_rollback | regression_detected
    detail: dict[str, Any]
    actor_id: uuid.UUID | None
    created_at: datetime
