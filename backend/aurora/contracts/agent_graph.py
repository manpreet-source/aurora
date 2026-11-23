"""agent_graph contract: LangGraph bounded supervisor workflow. Task engine owns durability; LangGraph owns
bounded reasoning state (checkpoints persisted in DB)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .agent_messages import RunLimits
from .common import RequestSchema, Schema


class WorkflowPhase(StrEnum):
    plan = "plan"
    delegate = "delegate"
    collect = "collect"
    evaluate = "evaluate"
    synthesize = "synthesize"
    done = "done"


class WorkflowStatus(StrEnum):
    queued = "queued"
    running = "running"
    waiting_approval = "waiting_approval"  # human-approval interrupt node
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    limit_exceeded = "limit_exceeded"


WORKFLOW_TASK_KIND = "agent.workflow"  # exactly ONE lifecycle owner: the task engine (this kind), not LangGraph


class WorkflowCreate(RequestSchema):
    goal: str = Field(min_length=1, max_length=8000)
    agents: list[str] = Field(default_factory=list, max_length=12)  # allowed worker agent keys; empty = all enabled
    limits: RunLimits = Field(default_factory=RunLimits)
    require_plan_approval: bool = False  # inserts a human-approval interrupt after `plan`
    model_id: uuid.UUID | None = None
    input: dict[str, Any] = Field(default_factory=dict)


class WorkflowOut(Schema):
    id: uuid.UUID  # == run id in agent_messages
    run_id: uuid.UUID
    task_id: uuid.UUID
    goal: str
    status: WorkflowStatus
    phase: WorkflowPhase
    step_count: int
    max_steps: int
    plan: list[dict[str, Any]] | None = None  # [{id, agent, instruction, depends_on}]
    result: dict[str, Any] | None = None
    pending_approval_id: uuid.UUID | None = None
    simulated: bool = False
    checkpoint_count: int = 0
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class CheckpointOut(Schema):
    id: uuid.UUID
    workflow_id: uuid.UUID
    seq: int
    phase: WorkflowPhase
    node: str
    state_summary: dict[str, Any]  # bounded summary; the full LangGraph state is stored internally
    created_at: datetime


class WorkflowResumeIn(RequestSchema):
    approval_id: uuid.UUID  # the security approval bound to this workflow interrupt
