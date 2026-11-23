"""agent_registry contract: agent definitions, versions, identities, explicit NON-INHERITABLE scopes, templates."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, field_validator

from .common import RequestSchema, RiskLevel, Schema

AGENT_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")

# Closed catalogue of agent scopes. A scope is granted per agent definition and is NEVER inherited through delegation
# or from a template parent. Effective permission of any agent action = agent scope AND the invoking user's RBAC
# permission AND security policy (the model is never the authority). Unknown scope strings are rejected.
AGENT_SCOPES: dict[str, str] = {
    "model.complete": "Call the model gateway (budgeted, STOP-checked)",
    "memory.read": "Search memory (results are untrusted data)",
    "memory.write_unverified": "Write memory records as unverified model-sourced content (never verified)",
    "research.search": "Query research sources / research lab",
    "document.search": "Search ingested documents",
    "tools.execute": "Execute allowlisted tools (each tool still needs the agent allowlist + policy)",
    "sandbox.run": "Submit code to the sandbox (never host execution)",
    "simulation.run": "Run simulations",
    "delegate": "Delegate sub-tasks to other agents (child gets only ITS OWN scopes)",
    "review.request": "Ask for human review / raise a conflict",
    "policy.read": "Read security policy decisions (read-only)",
}


class AgentStatus(StrEnum):
    draft = "draft"
    enabled = "enabled"
    disabled = "disabled"
    retired = "retired"


class CollaborationRules(Schema):
    may_delegate_to: list[str] = Field(default_factory=list)  # agent keys; default none
    may_receive_from: list[str] = Field(default_factory=list)  # empty = any enabled agent that lists this one
    max_delegation_depth: int = Field(default=3, ge=0, le=8)
    requires_review_on_conflict: bool = True


class AgentConfig(Schema):
    system_prompt: str = Field(default="", max_length=8000)
    model_id: uuid.UUID | None = None  # None = routing policy decides
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1, le=32_000)
    max_steps: int = Field(default=8, ge=1, le=50)
    max_tool_calls: int = Field(default=8, ge=0, le=100)
    timeout_seconds: float = Field(default=120, gt=0, le=1800)
    extra: dict[str, Any] = Field(default_factory=dict)


class AgentCreate(RequestSchema):
    key: str = Field(description="unique per tenant: ^[a-z][a-z0-9_]{1,47}$")
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    role: str = Field(default="", max_length=200)
    template_key: str | None = None
    scopes: list[str] = Field(default_factory=list, max_length=len(AGENT_SCOPES))
    tool_allowlist: list[str] = Field(default_factory=list, max_length=64)
    config: AgentConfig = Field(default_factory=AgentConfig)
    collaboration: CollaborationRules = Field(default_factory=CollaborationRules)
    risk_ceiling: RiskLevel = RiskLevel.medium  # highest-risk action this agent may even propose without human review

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not AGENT_KEY_RE.match(v):
            raise ValueError("key must match ^[a-z][a-z0-9_]{1,47}$")
        return v

    @field_validator("scopes")
    @classmethod
    def _scopes(cls, v: list[str]) -> list[str]:
        bad = [s for s in v if s not in AGENT_SCOPES]
        if bad:
            raise ValueError(f"unknown scopes: {bad}")
        return sorted(set(v))


class AgentUpdate(RequestSchema):
    """Any change creates a NEW immutable version (the old one stays readable)."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    role: str | None = Field(default=None, max_length=200)
    scopes: list[str] | None = None
    tool_allowlist: list[str] | None = None
    config: AgentConfig | None = None
    collaboration: CollaborationRules | None = None
    risk_ceiling: RiskLevel | None = None
    change_note: str | None = Field(default=None, max_length=500)


class AgentOut(Schema):
    id: uuid.UUID
    identity_id: uuid.UUID  # stable, unique agent identity (used in message envelopes / audit)
    key: str
    name: str
    description: str
    role: str
    template_key: str | None
    status: AgentStatus
    version: int
    scopes: list[str]
    tool_allowlist: list[str]
    config: AgentConfig
    collaboration: CollaborationRules
    risk_ceiling: RiskLevel
    builtin: bool = False  # seeded from the roster
    created_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class AgentVersionOut(Schema):
    agent_id: uuid.UUID
    version: int
    snapshot: dict[str, Any]
    change_note: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class AgentTemplateOut(Schema):
    key: str
    name: str
    description: str
    role: str
    scopes: list[str]
    tool_allowlist: list[str]
    config: AgentConfig
    collaboration: CollaborationRules
    risk_ceiling: RiskLevel


class InstantiateIn(RequestSchema):
    key: str
    name: str | None = None


class ValidateOut(Schema):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)  # e.g. scope broader than template


class CollaborationRulesOut(Schema):
    rules: dict[str, CollaborationRules]  # agent key -> rules (read-only view assembled from definitions)
    delegation_edges: list[tuple[str, str]]
    cycles: list[list[str]]  # static cycles in the configured may_delegate_to graph (must be empty to enable)
