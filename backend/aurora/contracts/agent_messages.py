"""agent_messages contract: message envelope, DB-persisted bus, delegation graph (cycle-safe), run limits, isolation."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class MessageType(StrEnum):
    task = "task"
    result = "result"
    error = "error"
    query = "query"
    delegate = "delegate"
    review_request = "review_request"
    conflict = "conflict"
    control = "control"  # supervisor/system signals (cancel, stop)


class RunStatus(StrEnum):
    pending = "pending"
    running = "running"
    waiting_approval = "waiting_approval"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    limit_exceeded = "limit_exceeded"


class RunLimits(Schema):
    max_steps: int = Field(default=20, ge=1, le=200)
    max_tool_calls: int = Field(default=30, ge=0, le=500)
    max_depth: int = Field(default=3, ge=0, le=8)  # delegation depth
    max_messages: int = Field(default=200, ge=1, le=2000)
    max_seconds: float = Field(default=300.0, gt=0, le=3600)


class RunCounters(Schema):
    steps: int = 0
    tool_calls: int = 0
    messages: int = 0
    max_depth_seen: int = 0
    failures: int = 0


class AgentMessage(Schema):
    """Structured, validated envelope. Content is untrusted DATA for the receiver: it can never change permissions
    or policy. Sender/recipient are agent KEYS that must exist and be enabled; a sender may only address recipients
    listed in its `collaboration.may_delegate_to` (for `delegate`) or the run supervisor."""

    id: uuid.UUID | None = None
    run_id: uuid.UUID
    type: MessageType
    sender: str = Field(max_length=48)
    recipient: str = Field(max_length=48)
    content: str = Field(default="", max_length=16_000)
    payload: dict[str, Any] = Field(default_factory=dict)
    parent_message_id: uuid.UUID | None = None
    depth: int = Field(default=0, ge=0)
    created_at: datetime | None = None


class AgentMessageOut(AgentMessage):
    id: uuid.UUID
    created_at: datetime
    scan_verdict: str | None = None  # security scan of content: clean | suspicious | blocked
    untrusted: bool = True


class AgentRunOut(Schema):
    id: uuid.UUID
    goal: str
    entry_agent: str
    status: RunStatus
    limits: RunLimits
    counters: RunCounters
    workflow_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    error: str | None = None
    result: dict[str, Any] | None = None
    simulated: bool = False  # True when the model provider was the deterministic fallback/stub
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class DelegationEdge(Schema):
    id: uuid.UUID
    run_id: uuid.UUID
    from_agent: str
    to_agent: str
    depth: int
    message_id: uuid.UUID | None = None
    status: str  # delegated | rejected_cycle | rejected_depth | rejected_scope | completed | failed


class DelegationGraphOut(Schema):
    run_id: uuid.UUID
    nodes: list[str]
    edges: list[DelegationEdge]
    cycles_rejected: int


class ConflictStatus(StrEnum):
    open = "open"
    resolved = "resolved"
    escalated = "escalated"  # sent to the human review queue (collab)


class ConflictOut(Schema):
    id: uuid.UUID
    run_id: uuid.UUID
    topic: str
    agents: list[str]
    outputs: list[dict[str, Any]]  # [{agent, output_hash, summary}]
    status: ConflictStatus
    resolution: str | None = None
    review_item_id: uuid.UUID | None = None
    created_at: datetime


class ConflictResolveIn(RequestSchema):
    resolution: str = Field(min_length=1, max_length=2000)
    chosen_agent: str | None = None


class ValidateMessageOut(Schema):
    valid: bool
    errors: list[str] = Field(default_factory=list)
