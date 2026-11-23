"""tools contract: tool registry, per-agent allowlists (default deny), guarded execution, execution log."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import Availability, RequestSchema, RiskLevel, Schema

BUILTIN_TOOLS: tuple[str, ...] = ("calculator", "web_fetch", "memory_search", "file_read", "document_search")


class ToolStatus(StrEnum):
    succeeded = "succeeded"
    failed = "failed"
    denied = "denied"  # not allowlisted / policy denied / unknown tool (deny by default)
    approval_required = "approval_required"
    timeout = "timeout"
    blocked = "blocked"  # SSRF / egress allowlist / path jail / STOP


class ToolOut(Schema):
    name: str
    description: str
    input_schema: dict[str, Any]
    risk_level: RiskLevel
    requires_approval: bool  # derived from the security policy for `tool.invoke.<name>`, never from the model
    timeout_seconds: float
    availability: Availability
    enabled: bool
    builtin: bool = True
    egress: bool = False  # contacts an external host (approved-domain allowlist applies)


class ToolUpdate(RequestSchema):
    enabled: bool | None = None
    timeout_seconds: float | None = Field(default=None, gt=0, le=120)


class AllowlistOut(Schema):
    agent_key: str
    tools: list[str]  # anything not listed is denied
    updated_at: datetime | None = None


class AllowlistIn(RequestSchema):
    tools: list[str] = Field(max_length=64)


class ToolExecuteIn(RequestSchema):
    args: dict[str, Any] = Field(default_factory=dict)
    agent_key: str | None = None  # when set, the agent's allowlist is enforced; users acting directly pass None
    approval_id: uuid.UUID | None = None  # must be bound to exactly this tool+args (hash)


class ToolResult(Schema):
    """Cross-module result type (see protocols.ToolGateway). Output is untrusted DATA (scanned before reuse)."""

    status: ToolStatus
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0
    untrusted: bool = True
    scan_verdict: str | None = None  # clean | suspicious | blocked (security.scan_text on text output)
    approval_id: uuid.UUID | None = None


class ToolExecutionOut(Schema):
    id: uuid.UUID
    tool: str
    agent_key: str | None = None
    run_id: uuid.UUID | None = None
    status: ToolStatus
    args_hash: str  # raw args are stored redacted/truncated; see module docs
    args_preview: dict[str, Any] = Field(default_factory=dict)
    output_preview: str | None = None
    error: str | None = None
    risk_level: RiskLevel
    duration_ms: float
    created_by: uuid.UUID
    created_at: datetime
