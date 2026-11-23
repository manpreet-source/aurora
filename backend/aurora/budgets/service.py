"""Budget logic. Windows are fixed UTC calendar windows (day / month); `lifetime` never resets.

A budget applies to a request when it is enabled and its scope matches: tenant (always), user (ctx.user_id),
task (task_id), conversation (conversation_id). Hard-limit violations make `check` raise BudgetExceeded;
soft-limit violations and >=80% usage produce warnings only.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..clock import ensure_utc, utcnow
from ..contracts.budgets import (
    BudgetCheckOut,
    BudgetCreate,
    BudgetOut,
    BudgetPeriod,
    BudgetScope,
    BudgetUpdate,
)
from ..contracts.common import AuthContext
from ..contracts.system import BudgetsSection
from ..errors import BudgetExceeded, Conflict, NotFound, ValidationFailed
from .models import Budget, UsageRecord

log = logging.getLogger("aurora.budgets")
WARN_RATIO = 0.8


def window_start_for(period: str, now: datetime, created_at: datetime | None = None) -> datetime:
    now = ensure_utc(now)
    if period == BudgetPeriod.day:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == BudgetPeriod.month:
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return ensure_utc(created_at) if created_at else now


def _is_stale(b: Budget, now: datetime) -> bool:
    return b.period != BudgetPeriod.lifetime and ensure_utc(b.window_start) < window_start_for(b.period, now)


def _audit(db: Session, ctx: AuthContext, action: str, resource_id: Any, outcome: str = "success",
           details: dict[str, Any] | None = None) -> None:
    try:
        from ..audit import service as audit_service  # lazy: audit may not be loaded
    except ImportError:
        log.warning("audit module unavailable; event %s not recorded", action)
        return
    audit_service.record(db, ctx, action, resource_type="budget", resource_id=str(resource_id) if resource_id else None,
                         outcome=outcome, details=details or {})


# ---------------------------------------------------------------- views
@dataclass
class _Eff:
    """Effective usage of a budget now (0 if its window has rolled over)."""

    tokens: int
    cost: float
    seconds: float
    window_start: datetime


def _effective(b: Budget, now: datetime) -> _Eff:
    if _is_stale(b, now):
        return _Eff(0, 0.0, 0.0, window_start_for(b.period, now))
    return _Eff(b.used_tokens, b.used_cost_usd, b.used_seconds, ensure_utc(b.window_start))


def to_out(b: Budget, now: datetime | None = None) -> BudgetOut:
    e = _effective(b, now or utcnow())
    return BudgetOut(id=b.id, scope=BudgetScope(b.scope), scope_id=b.scope_id, period=BudgetPeriod(b.period),
                     max_tokens=b.max_tokens, max_cost_usd=b.max_cost_usd, max_seconds=b.max_seconds,
                     hard_limit=b.hard_limit, used_tokens=e.tokens, used_cost_usd=e.cost, used_seconds=e.seconds,
                     window_start=e.window_start, enabled=b.enabled)


# ---------------------------------------------------------------- CRUD
def _validate_shape(scope: str, scope_id: uuid.UUID | None, period: str) -> None:
    if scope == BudgetScope.tenant and scope_id is not None:
        raise ValidationFailed("Tenant budgets must not have a scope_id", details={"field": "scope_id"})
    if scope != BudgetScope.tenant and scope_id is None:
        raise ValidationFailed(f"scope_id is required for scope '{scope}'", details={"field": "scope_id"})
    if scope in (BudgetScope.task, BudgetScope.conversation) and period != BudgetPeriod.lifetime:
        raise ValidationFailed(f"Scope '{scope}' only supports period 'lifetime'", details={"field": "period"})


def _require_a_limit(tokens: Any, cost: Any, seconds: Any) -> None:
    if tokens is None and cost is None and seconds is None:
        raise ValidationFailed("At least one of max_tokens, max_cost_usd, max_seconds is required")


def list_budgets(db: Session, ctx: AuthContext) -> list[BudgetOut]:
    rows = db.execute(select(Budget).where(Budget.tenant_id == ctx.tenant_id)
                      .order_by(Budget.created_at.desc(), Budget.id.desc())).scalars().all()
    now = utcnow()
    return [to_out(b, now) for b in rows]


def _get(db: Session, ctx: AuthContext, budget_id: uuid.UUID) -> Budget:
    b = db.execute(select(Budget).where(Budget.id == budget_id, Budget.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if b is None:
        raise NotFound("Budget not found")
    return b


def create_budget(db: Session, ctx: AuthContext, body: BudgetCreate) -> BudgetOut:
    _validate_shape(body.scope, body.scope_id, body.period)
    _require_a_limit(body.max_tokens, body.max_cost_usd, body.max_seconds)
    dup = db.execute(select(Budget.id).where(
        Budget.tenant_id == ctx.tenant_id, Budget.scope == body.scope, Budget.period == body.period,
        Budget.scope_id.is_(None) if body.scope_id is None else Budget.scope_id == body.scope_id)).first()
    if dup:
        raise Conflict("A budget for this scope and period already exists", details={"budget_id": str(dup[0])})
    now = utcnow()
    b = Budget(tenant_id=ctx.tenant_id, scope=body.scope.value, scope_id=body.scope_id, period=body.period.value,
               max_tokens=body.max_tokens, max_cost_usd=body.max_cost_usd, max_seconds=body.max_seconds,
               hard_limit=body.hard_limit, window_start=window_start_for(body.period, now, now))
    db.add(b)
    db.flush()
    _audit(db, ctx, "budget.create", b.id, details={"scope": b.scope, "period": b.period, "hard_limit": b.hard_limit})
    return to_out(b, now)


def update_budget(db: Session, ctx: AuthContext, budget_id: uuid.UUID, body: BudgetUpdate) -> BudgetOut:
    b = _get(db, ctx, budget_id)
    changes = body.model_dump(exclude_unset=True)  # explicit null on a max_* field clears that limit
    for flag in ("hard_limit", "enabled"):
        if flag in changes and changes[flag] is None:
            raise ValidationFailed(f"'{flag}' cannot be null", details={"field": flag})
    merged = {k: changes.get(k, getattr(b, k)) for k in ("max_tokens", "max_cost_usd", "max_seconds")}
    _require_a_limit(*merged.values())
    for k, v in changes.items():
        setattr(b, k, v)
    db.flush()
    _audit(db, ctx, "budget.update", b.id, details={"fields": sorted(changes)})
    return to_out(b)


def delete_budget(db: Session, ctx: AuthContext, budget_id: uuid.UUID) -> None:
    b = _get(db, ctx, budget_id)
    db.delete(b)
    db.flush()
    _audit(db, ctx, "budget.delete", budget_id)


# ---------------------------------------------------------------- enforcement
def _applicable(db: Session, ctx: AuthContext, task_id: uuid.UUID | None,
                conversation_id: uuid.UUID | None) -> list[Budget]:
    conds = [(Budget.scope == BudgetScope.tenant)]
    conds.append((Budget.scope == BudgetScope.user) & (Budget.scope_id == ctx.user_id))
    if task_id:
        conds.append((Budget.scope == BudgetScope.task) & (Budget.scope_id == task_id))
    if conversation_id:
        conds.append((Budget.scope == BudgetScope.conversation) & (Budget.scope_id == conversation_id))
    return list(db.execute(select(Budget).where(Budget.tenant_id == ctx.tenant_id, Budget.enabled.is_(True),
                                                or_(*conds))).scalars())


def _validate_amounts(tokens: float, cost_usd: float, seconds: float) -> None:
    if tokens < 0 or cost_usd < 0 or seconds < 0:
        raise ValidationFailed("tokens, cost_usd and seconds must be >= 0")


def _label(b: Budget) -> str:
    return f"{b.scope}/{b.period} budget {b.id}"


def evaluate(db: Session, ctx: AuthContext, *, tokens: int = 0, cost_usd: float = 0.0, seconds: float = 0.0,
             task_id: uuid.UUID | None = None, conversation_id: uuid.UUID | None = None) -> BudgetCheckOut:
    """Pure dry-run: never raises for limits. `allowed` is False iff a hard limit would be exceeded."""
    _validate_amounts(tokens, cost_usd, seconds)
    now = utcnow()
    warnings: list[str] = []
    hard_violations: list[uuid.UUID] = []
    soft_violations: list[uuid.UUID] = []
    rem_tokens: int | None = None
    rem_cost: float | None = None
    for b in _applicable(db, ctx, task_id, conversation_id):
        e = _effective(b, now)
        exceeded: list[str] = []
        near: list[str] = []
        for name, used, delta, cap in (("tokens", e.tokens, tokens, b.max_tokens),
                                       ("cost_usd", e.cost, cost_usd, b.max_cost_usd),
                                       ("seconds", e.seconds, seconds, b.max_seconds)):
            if cap is None:
                continue
            projected = used + delta
            if projected > cap or (used >= cap and used > 0):
                exceeded.append(name)
            elif cap > 0 and projected >= WARN_RATIO * cap:
                near.append(name)
            if name == "tokens":
                r = max(0, int(cap - projected))
                rem_tokens = r if rem_tokens is None else min(rem_tokens, r)
            elif name == "cost_usd":
                r2 = max(0.0, cap - projected)
                rem_cost = r2 if rem_cost is None else min(rem_cost, r2)
        if exceeded:
            kind = "hard limit exceeded" if b.hard_limit else "soft limit exceeded"
            warnings.append(f"{_label(b)}: {kind} ({', '.join(exceeded)})")
            (hard_violations if b.hard_limit else soft_violations).append(b.id)
        if near:
            warnings.append(f"{_label(b)}: >=80% used ({', '.join(near)})")
    return BudgetCheckOut(allowed=not hard_violations, warnings=warnings,
                          violated_budget_ids=hard_violations + soft_violations,
                          remaining_tokens=rem_tokens, remaining_cost_usd=rem_cost)


def check(db: Session, ctx: AuthContext, *, tokens: int = 0, cost_usd: float = 0.0, seconds: float = 0.0,
          task_id: uuid.UUID | None = None, conversation_id: uuid.UUID | None = None) -> BudgetCheckOut:
    """Raises BudgetExceeded when a hard limit would be exceeded. The denial is audited and committed
    immediately (the raised error would otherwise roll the audit row back)."""
    out = evaluate(db, ctx, tokens=tokens, cost_usd=cost_usd, seconds=seconds, task_id=task_id,
                   conversation_id=conversation_id)
    if not out.allowed:
        hard_ids = [str(i) for i in out.violated_budget_ids]
        _audit(db, ctx, "budget.exceeded", None, outcome="denied",
               details={"budget_ids": hard_ids, "tokens": tokens, "cost_usd": cost_usd, "seconds": seconds})
        db.commit()
        raise BudgetExceeded("Budget exceeded", details={"violated_budget_ids": hard_ids, "warnings": out.warnings})
    return out


def record_usage(db: Session, ctx: AuthContext, *, tokens: int, cost_usd: float, seconds: float,
                 task_id: uuid.UUID | None = None, conversation_id: uuid.UUID | None = None) -> None:
    """Account real usage: ledger row + atomic increments on every applicable budget (windows rolled first)."""
    _validate_amounts(tokens, cost_usd, seconds)
    now = utcnow()
    db.add(UsageRecord(tenant_id=ctx.tenant_id, created_at=now, user_id=ctx.user_id, tokens=int(tokens),
                       cost_usd=float(cost_usd), seconds=float(seconds), task_id=task_id,
                       conversation_id=conversation_id))
    for b in _applicable(db, ctx, task_id, conversation_id):
        where = [Budget.id == b.id, Budget.tenant_id == ctx.tenant_id]
        if _is_stale(b, now):
            ws = window_start_for(b.period, now)
            db.execute(update(Budget).where(*where, Budget.window_start < ws)
                       .values(used_tokens=0, used_cost_usd=0.0, used_seconds=0.0, window_start=ws))
        values = {"used_tokens": Budget.used_tokens + int(tokens), "used_cost_usd": Budget.used_cost_usd + cost_usd,
                  "used_seconds": Budget.used_seconds + seconds}
        db.execute(update(Budget).where(*where).values(**values).execution_options(synchronize_session=False))
    db.flush()


# ---------------------------------------------------------------- overview
def overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    now = utcnow()
    day = window_start_for(BudgetPeriod.day, now)
    tok, cost = db.execute(select(func.coalesce(func.sum(UsageRecord.tokens), 0),
                                  func.coalesce(func.sum(UsageRecord.cost_usd), 0.0))
                           .where(UsageRecord.tenant_id == ctx.tenant_id, UsageRecord.created_at >= day)).one()
    at_risk = 0
    for b in db.execute(select(Budget).where(Budget.tenant_id == ctx.tenant_id, Budget.enabled.is_(True),
                                             Budget.hard_limit.is_(True))).scalars():
        e = _effective(b, now)
        if any(cap and used >= WARN_RATIO * cap for used, cap in
               ((e.tokens, b.max_tokens), (e.cost, b.max_cost_usd), (e.seconds, b.max_seconds))):
            at_risk += 1
    return BudgetsSection(tokens_used_today=int(tok), cost_usd_today=float(cost), budgets_at_risk=at_risk).model_dump()
