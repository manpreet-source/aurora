"""budgets contract (basic token / cost / time limits)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from .common import RequestSchema, Schema


class BudgetScope(StrEnum):
    tenant = "tenant"
    user = "user"
    task = "task"
    conversation = "conversation"


class BudgetPeriod(StrEnum):
    day = "day"
    month = "month"
    lifetime = "lifetime"  # for task/conversation scopes


class BudgetOut(Schema):
    id: uuid.UUID
    scope: BudgetScope
    scope_id: uuid.UUID | None  # user/task/conversation id; None for tenant
    period: BudgetPeriod
    max_tokens: int | None
    max_cost_usd: float | None
    max_seconds: float | None
    hard_limit: bool  # True => exceeding raises BudgetExceeded; False => warning only
    used_tokens: int
    used_cost_usd: float
    used_seconds: float
    window_start: datetime
    enabled: bool


class BudgetCreate(RequestSchema):
    scope: BudgetScope = BudgetScope.tenant
    scope_id: uuid.UUID | None = None
    period: BudgetPeriod = BudgetPeriod.day
    max_tokens: int | None = Field(default=None, ge=1)
    max_cost_usd: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, ge=0)
    hard_limit: bool = True


class BudgetUpdate(RequestSchema):
    max_tokens: int | None = Field(default=None, ge=1)
    max_cost_usd: float | None = Field(default=None, ge=0)
    max_seconds: float | None = Field(default=None, ge=0)
    hard_limit: bool | None = None
    enabled: bool | None = None


class BudgetCheckIn(RequestSchema):
    tokens: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0
    task_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None


class BudgetCheckOut(Schema):
    allowed: bool
    warnings: list[str]
    violated_budget_ids: list[uuid.UUID]
    remaining_tokens: int | None = None
    remaining_cost_usd: float | None = None


class BudgetEnvelope(Schema):
    """Carried in ExecutionContext. None = unlimited for that dimension."""

    max_tokens: int | None = None
    max_cost_usd: float | None = None
    max_seconds: float | None = None
    used_tokens: int = 0
    used_cost_usd: float = 0.0
