from __future__ import annotations

import threading
import time
import uuid
from datetime import timedelta
from typing import Any

import pytest
from aurora.audit import service as audit_service
from aurora.budgets import service as budget_service
from aurora.clock import utcnow
from aurora.contracts.budgets import BudgetCreate, BudgetEnvelope
from aurora.contracts.common import Maturity
from aurora.contracts.intelligence import (
    CancellationToken,
    Cancelled,
    EvaluationReport,
    ExecutionContext,
    ModuleHealth,
    ModuleRequest,
    ModuleResult,
)
from aurora.contracts.security import StopIn
from aurora.errors import BudgetExceeded, Forbidden, NotFound, SystemStopped, Unavailable
from aurora.intelligence.registry import (
    DeadlineExceeded,
    DuplicateModule,
    ExecutionCancelled,
    ModuleFailed,
    ModuleRegistry,
)
from aurora.security import service as security_service

REQ = ModuleRequest(operation="echo", payload={"x": 1})


class Double:
    """Test double implementing the protocol (never registered in the app)."""

    version = "0.0.1"
    maturity = Maturity.simulated

    def __init__(self, name: str = "double", *, init_error: bool = False, init_sleep: float = 0.0,
                 shutdown_error: bool = False, health: ModuleHealth | None = None, order: list[str] | None = None,
                 tokens: int = 0, behaviour: Any = None) -> None:
        self.name = name
        self.init_error, self.init_sleep, self.shutdown_error = init_error, init_sleep, shutdown_error
        self._health, self.order, self.tokens, self.behaviour = health, order, tokens, behaviour
        self.calls = 0
        self.last_ctx: ExecutionContext | None = None
        self.shut = False

    def initialize(self, config: dict[str, Any]) -> None:
        time.sleep(self.init_sleep)
        if self.init_error:
            raise RuntimeError("boom")
        if self.order is not None:
            self.order.append(self.name)

    def execute(self, ctx: ExecutionContext, request: ModuleRequest) -> ModuleResult:
        self.calls += 1
        self.last_ctx = ctx
        if self.behaviour:
            return self.behaviour(ctx)
        return ModuleResult(ok=True, output={"op": request.operation}, completion_tokens=self.tokens, simulated=True)

    def evaluate(self, ctx: ExecutionContext, cases: list[Any]) -> EvaluationReport:
        return EvaluationReport(module=self.name, passed=0, failed=0, score=0.0)

    def health_check(self) -> ModuleHealth:
        if self._health is None:
            return ModuleHealth(status="ok")
        return self._health

    def shutdown(self) -> None:
        if self.order is not None:
            self.order.append("down:" + self.name)
        self.shut = True
        if self.shutdown_error:
            raise RuntimeError("shutdown boom")


def _ready(reg: ModuleRegistry, mod: Double, **kw: Any) -> Double:
    reg.register(mod, **kw)
    reg.initialize_all()
    return mod


# ---------------------------------------------------------------- registration / lifecycle
def test_register_rejects_duplicates_and_non_modules():
    reg = ModuleRegistry()
    reg.register(Double("a"))
    with pytest.raises(DuplicateModule):
        reg.register(Double("a"))
    with pytest.raises(TypeError):
        reg.register(object())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        reg.register(Double("Bad Name"))


def test_unregister_unknown_and_known():
    reg = ModuleRegistry()
    with pytest.raises(NotFound):
        reg.unregister("nope")
    m = _ready(reg, Double("a"))
    reg.unregister("a")
    assert m.shut and reg.names() == []


def test_deterministic_init_and_reverse_shutdown_order():
    order: list[str] = []
    reg = ModuleRegistry()
    for name, prio in (("zeta", 100), ("alpha", 100), ("first", 1)):
        reg.register(Double(name, order=order), priority=prio)
    assert reg.names() == ["first", "alpha", "zeta"]
    reg.initialize_all()
    reg.shutdown_all()
    assert order == ["first", "alpha", "zeta", "down:zeta", "down:alpha", "down:first"]


def test_init_failure_is_isolated_and_marked_failed():
    reg = ModuleRegistry()
    bad = Double("bad", init_error=True)
    good = Double("good")
    reg.register(bad, priority=1)
    reg.register(good, priority=2)
    reg.initialize_all()  # must not raise
    assert reg.get("bad").state == "failed" and "boom" in (reg.get("bad").error or "")
    assert reg.get("good").state == "ready"
    assert reg.health("bad").status == "down"


def test_init_timeout_marks_failed():
    reg = ModuleRegistry(lifecycle_timeout=0.1)
    reg.register(Double("slow", init_sleep=1.0))
    t0 = time.monotonic()
    reg.initialize_all()
    assert time.monotonic() - t0 < 0.8
    assert reg.get("slow").state == "failed" and "timed out" in (reg.get("slow").error or "")


def test_health_check_exception_and_timeout_become_down():
    class Boom(Double):
        def health_check(self) -> ModuleHealth:
            raise RuntimeError("nope")

    class Hang(Double):
        def health_check(self) -> ModuleHealth:
            time.sleep(1)
            return ModuleHealth(status="ok")

    reg = ModuleRegistry(lifecycle_timeout=0.1)
    _ready(reg, Boom("boom"))
    _ready(reg, Hang("hang"))
    _ready(reg, Double("fine", health=ModuleHealth(status="degraded", detail="slow")))
    assert reg.health("boom").status == "down"
    assert reg.health("hang").status == "down"
    assert reg.health("fine").status == "degraded"


def test_shutdown_failure_isolated():
    reg = ModuleRegistry()
    a = _ready(reg, Double("a", shutdown_error=True), priority=2)
    b = _ready(reg, Double("b"), priority=1)
    reg.shutdown_all()
    assert a.shut and b.shut
    assert reg.get("a").state == "failed" and reg.get("b").state == "stopped"


# ---------------------------------------------------------------- execute guards
def test_execute_success_audited_and_ctx_enforced(db, owner_ctx):
    reg = ModuleRegistry()
    m = _ready(reg, Double("echo"))
    dl = utcnow() + timedelta(seconds=30)
    res = reg.execute(db, owner_ctx, "echo", REQ, deadline=dl)
    assert res.ok and res.simulated
    assert m.last_ctx is not None and m.last_ctx.auth is owner_ctx and m.last_ctx.deadline == dl
    events, _ = audit_service.query_events(db, owner_ctx.tenant_id, action="intelligence.execute")
    assert len(events) == 1 and events[0].outcome == "success" and events[0].resource_id == "echo"
    assert events[0].details["operation"] == "echo"
    assert "x" not in str(events[0].details.get("payload", ""))  # payload is not audited


def test_execute_unknown_and_not_ready(db, owner_ctx):
    reg = ModuleRegistry()
    with pytest.raises(NotFound):
        reg.execute(db, owner_ctx, "missing", REQ)
    reg.register(Double("bad", init_error=True))
    reg.initialize_all()
    with pytest.raises(Unavailable):
        reg.execute(db, owner_ctx, "bad", REQ)
    events, _ = audit_service.query_events(db, owner_ctx.tenant_id, action="intelligence.execute")
    assert [e.outcome for e in events] == ["denied"]


def test_permission_enforced_before_delegating(db, make_ctx):
    reg = ModuleRegistry()
    m = _ready(reg, Double("echo"), permission="intelligence:run")
    weak = make_ctx(permissions={"system:read"})
    with pytest.raises(Forbidden):
        reg.execute(db, weak, "echo", REQ)
    with pytest.raises(Forbidden):
        reg.execute(db, make_ctx(permissions={"intelligence:run"}), "echo", REQ, permission="other:perm")
    assert m.calls == 0
    ok = reg.execute(db, make_ctx(permissions={"intelligence:run", "other:perm"}), "echo", REQ, permission="other:perm")
    assert ok.ok and m.calls == 1
    events, _ = audit_service.query_events(db, weak.tenant_id, action="intelligence.execute")
    assert sorted(e.outcome for e in events) == ["denied", "denied", "success"]


def test_stop_blocks_execution(db, owner_ctx):
    reg = ModuleRegistry()
    m = _ready(reg, Double("echo"))
    security_service.engage_stop(db, owner_ctx, StopIn(reason="test stop"))
    db.commit()
    with pytest.raises(SystemStopped):
        reg.execute(db, owner_ctx, "echo", REQ)
    assert m.calls == 0
    security_service.release_stop(db, owner_ctx)
    db.commit()
    assert reg.execute(db, owner_ctx, "echo", REQ).ok


def test_expired_deadline_and_cancelled_token_block(db, owner_ctx):
    reg = ModuleRegistry()
    m = _ready(reg, Double("echo"))
    with pytest.raises(DeadlineExceeded):
        reg.execute(db, owner_ctx, "echo", REQ, deadline=utcnow() - timedelta(seconds=1))
    tok = CancellationToken()
    tok.cancel("user stop")
    with pytest.raises(ExecutionCancelled):
        reg.execute(db, owner_ctx, "echo", REQ, cancel=tok)
    assert m.calls == 0


def test_deadline_during_execution_cancels_module(db, owner_ctx):
    seen: dict[str, bool] = {}

    def slow(ctx: ExecutionContext) -> ModuleResult:
        ctx.cancel.wait(5)
        seen["cancelled"] = ctx.cancel.is_cancelled
        ctx.cancel.raise_if_cancelled()
        return ModuleResult(ok=True)

    reg = ModuleRegistry()
    _ready(reg, Double("slow", behaviour=slow))
    t0 = time.monotonic()
    with pytest.raises(DeadlineExceeded):
        reg.execute(db, owner_ctx, "slow", REQ, deadline=utcnow() + timedelta(milliseconds=150))
    assert time.monotonic() - t0 < 2
    assert seen.get("cancelled") is True


def test_external_cancel_during_execution(db, owner_ctx):
    def waits(ctx: ExecutionContext) -> ModuleResult:
        ctx.cancel.wait(5)
        raise Cancelled("stopped")

    reg = ModuleRegistry()
    _ready(reg, Double("w", behaviour=waits))
    tok = CancellationToken()
    threading.Timer(0.1, tok.cancel, args=("stop",)).start()
    with pytest.raises(ExecutionCancelled):
        reg.execute(db, owner_ctx, "w", REQ, cancel=tok)


def test_exhausted_envelope_blocks_and_overrun_rejected(db, owner_ctx):
    reg = ModuleRegistry()
    m = _ready(reg, Double("echo", tokens=50))
    with pytest.raises(BudgetExceeded):
        reg.execute(db, owner_ctx, "echo", REQ, budget=BudgetEnvelope(max_tokens=10, used_tokens=10))
    assert m.calls == 0
    with pytest.raises(BudgetExceeded):  # module overran the envelope
        reg.execute(db, owner_ctx, "echo", REQ, budget=BudgetEnvelope(max_tokens=10))
    env = BudgetEnvelope(max_tokens=100)
    reg.execute(db, owner_ctx, "echo", REQ, budget=env)
    assert env.used_tokens == 50


def test_persistent_hard_budget_blocks_and_usage_recorded(db, owner_ctx):
    budget_service.create_budget(db, owner_ctx, BudgetCreate(max_tokens=100))
    db.commit()
    reg = ModuleRegistry()
    m = _ready(reg, Double("echo", tokens=100))
    reg.execute(db, owner_ctx, "echo", REQ)  # uses exactly 100
    with pytest.raises(BudgetExceeded):
        reg.execute(db, owner_ctx, "echo", REQ)
    assert m.calls == 1


def test_module_exception_is_controlled_and_audited(db, owner_ctx):
    def explode(ctx: ExecutionContext) -> ModuleResult:
        raise RuntimeError("kaput")

    reg = ModuleRegistry()
    _ready(reg, Double("x", behaviour=explode))
    with pytest.raises(ModuleFailed):
        reg.execute(db, owner_ctx, "x", REQ)
    assert reg.get("x").state == "ready" and reg.get("x").failures == 1
    events, _ = audit_service.query_events(db, owner_ctx.tenant_id, action="intelligence.execute")
    assert events[0].outcome == "failure"


def test_invalid_result_rejected(db, owner_ctx):
    reg = ModuleRegistry()
    _ready(reg, Double("x", behaviour=lambda ctx: {"ok": True}))
    with pytest.raises(ModuleFailed):
        reg.execute(db, owner_ctx, "x", REQ, task_id=uuid.uuid4())
