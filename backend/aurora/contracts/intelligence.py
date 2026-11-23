"""IntelligenceModule protocol: the seam for every future capability (agents, research, learning, quantum, ...).

Phase 1 ships NO implementations beyond test doubles; the 'planned/research' nav pages stay honest. A module
registered here must (a) never exceed the budget envelope, (b) poll ctx.cancel between units of work,
(c) respect ctx.deadline, (d) act only with ctx.auth's permissions, and (e) pass risky actions through
security.evaluate (policy engine) -- the framework gives it no shortcut around those.
"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import Field

from ..clock import utcnow
from .budgets import BudgetEnvelope
from .common import AuthContext, Maturity, Schema


class Cancelled(Exception):  # noqa: N818 - control-flow signal, mirrors asyncio.CancelledError
    """Raised by CancellationToken.raise_if_cancelled()."""


class CancellationToken:
    """Thread-safe cooperative cancellation. Created by the runner; handed to modules via ExecutionContext."""

    def __init__(self) -> None:
        self._ev = threading.Event()
        self.reason: str | None = None

    def cancel(self, reason: str = "cancelled") -> None:
        self.reason = reason
        self._ev.set()

    @property
    def is_cancelled(self) -> bool:
        return self._ev.is_set()

    def raise_if_cancelled(self) -> None:
        if self._ev.is_set():
            raise Cancelled(self.reason or "cancelled")

    def wait(self, timeout: float) -> bool:
        """Sleep up to timeout; returns True if cancelled meanwhile."""
        return self._ev.wait(timeout)


class ExecutionContext:
    """Everything a module needs to run on behalf of a caller. Plain class (holds a live token)."""

    def __init__(self, auth: AuthContext, *, deadline: datetime | None = None,
                 budget: BudgetEnvelope | None = None, cancel: CancellationToken | None = None,
                 task_id: Any = None, trace_id: str | None = None) -> None:
        self.auth = auth
        self.deadline = deadline
        self.budget = budget or BudgetEnvelope()
        self.cancel = cancel or CancellationToken()
        self.task_id = task_id
        self.trace_id = trace_id

    def check(self) -> None:
        """Call between units of work: raises Cancelled on cancel, TimeoutError past deadline."""
        self.cancel.raise_if_cancelled()
        if self.deadline is not None and utcnow() >= self.deadline:
            raise TimeoutError("deadline exceeded")


class ModuleRequest(Schema):
    operation: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ModuleResult(Schema):
    ok: bool
    output: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    simulated: bool = False  # MUST be True if output is produced by a stand-in, not the real capability


class EvalCase(Schema):
    name: str
    request: ModuleRequest
    expect: dict[str, Any] = Field(default_factory=dict)


class EvaluationReport(Schema):
    module: str
    passed: int
    failed: int
    score: float  # 0..1
    details: list[dict[str, Any]] = Field(default_factory=list)


class ModuleHealth(Schema):
    status: Literal["ok", "degraded", "down", "planned"]
    detail: str = ""


@runtime_checkable
class IntelligenceModule(Protocol):
    name: str
    version: str
    maturity: Maturity

    def initialize(self, config: dict[str, Any]) -> None: ...
    def execute(self, ctx: ExecutionContext, request: ModuleRequest) -> ModuleResult: ...
    def evaluate(self, ctx: ExecutionContext, cases: list[EvalCase]) -> EvaluationReport: ...
    def health_check(self) -> ModuleHealth: ...
    def shutdown(self) -> None: ...


class IntelligenceModuleOut(Schema):
    """Row of GET /intelligence/modules (registry state, read-only)."""

    name: str
    version: str
    maturity: Maturity
    state: Literal["registered", "ready", "failed", "stopped"]
    health: Literal["ok", "degraded", "down", "planned"] | None = None
    health_detail: str = ""
    error: str | None = None
    required_permission: str | None = None
    executions: int = 0
    failures: int = 0
