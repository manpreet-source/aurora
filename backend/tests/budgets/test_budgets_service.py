from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from aurora import clock
from aurora.budgets import service
from aurora.contracts.budgets import BudgetCreate, BudgetUpdate
from aurora.errors import BudgetExceeded, Conflict, NotFound, ValidationFailed


@pytest.fixture
def tdb(db, tenant_a):
    db.info["tenant_id"] = tenant_a
    return db


@pytest.fixture(autouse=True)
def _reset_clock():
    yield
    clock.set_clock(None)


def _mk(db, ctx, **kw):
    return service.create_budget(db, ctx, BudgetCreate(**kw))


def test_module_loaded(app):
    st = {m.name if hasattr(m, "name") else m["name"]: m for m in app.state.module_status}["budgets"]
    status = st.status if hasattr(st, "status") else st["status"]
    assert status == "loaded", st


def test_hard_limit_blocks_and_records(tdb, owner_ctx):
    _mk(tdb, owner_ctx, max_tokens=100)
    service.check(tdb, owner_ctx, tokens=60)
    service.record_usage(tdb, owner_ctx, tokens=60, cost_usd=0.1, seconds=1)
    with pytest.raises(BudgetExceeded) as ei:
        service.check(tdb, owner_ctx, tokens=50)
    assert ei.value.status_code == 429 and ei.value.details["violated_budget_ids"]
    out = service.check(tdb, owner_ctx, tokens=40)
    assert out.allowed and out.remaining_tokens == 0
    b = service.list_budgets(tdb, owner_ctx)[0]
    assert (b.used_tokens, b.used_cost_usd, b.used_seconds) == (60, 0.1, 1)


def test_soft_limit_warns_only(tdb, owner_ctx):
    _mk(tdb, owner_ctx, max_cost_usd=1.0, hard_limit=False)
    out = service.check(tdb, owner_ctx, cost_usd=2.0)
    assert out.allowed and out.violated_budget_ids and any("soft limit" in w for w in out.warnings)


def test_warn_at_80_percent(tdb, owner_ctx):
    _mk(tdb, owner_ctx, max_tokens=100)
    out = service.check(tdb, owner_ctx, tokens=85)
    assert out.allowed and any(">=80%" in w for w in out.warnings) and not out.violated_budget_ids


def test_zero_cost_budget_allows_free_blocks_paid(tdb, owner_ctx):
    _mk(tdb, owner_ctx, max_cost_usd=0)
    assert service.check(tdb, owner_ctx, tokens=10, cost_usd=0.0).allowed
    with pytest.raises(BudgetExceeded):
        service.check(tdb, owner_ctx, cost_usd=0.01)


def test_exhausted_blocks_zero_estimate(tdb, owner_ctx):
    _mk(tdb, owner_ctx, max_tokens=10)
    service.record_usage(tdb, owner_ctx, tokens=10, cost_usd=0, seconds=0)
    with pytest.raises(BudgetExceeded):
        service.check(tdb, owner_ctx)


def test_scopes_user_task_conversation(tdb, owner_ctx, make_ctx):
    task, conv = uuid.uuid4(), uuid.uuid4()
    _mk(tdb, owner_ctx, scope="user", scope_id=owner_ctx.user_id, max_tokens=10)
    _mk(tdb, owner_ctx, scope="task", scope_id=task, period="lifetime", max_tokens=5)
    _mk(tdb, owner_ctx, scope="conversation", scope_id=conv, period="lifetime", max_seconds=1)
    other = make_ctx(["owner"])  # different user, same tenant
    assert service.check(tdb, other, tokens=1000).allowed  # user budget not applicable
    assert service.check(tdb, owner_ctx, tokens=10).allowed
    with pytest.raises(BudgetExceeded):
        service.check(tdb, owner_ctx, tokens=11)
    with pytest.raises(BudgetExceeded):
        service.check(tdb, owner_ctx, tokens=6, task_id=task)
    assert service.check(tdb, owner_ctx, tokens=6, task_id=uuid.uuid4()).allowed
    with pytest.raises(BudgetExceeded):
        service.check(tdb, owner_ctx, seconds=2, conversation_id=conv)


def test_daily_window_rolls_over(tdb, owner_ctx):
    clock.set_clock(lambda: datetime(2026, 1, 1, 23, 0, tzinfo=UTC))
    _mk(tdb, owner_ctx, period="day", max_tokens=100)
    service.record_usage(tdb, owner_ctx, tokens=100, cost_usd=0, seconds=0)
    with pytest.raises(BudgetExceeded):
        service.check(tdb, owner_ctx, tokens=1)
    clock.set_clock(lambda: datetime(2026, 1, 2, 0, 5, tzinfo=UTC))
    assert service.list_budgets(tdb, owner_ctx)[0].used_tokens == 0
    assert service.check(tdb, owner_ctx, tokens=100).allowed
    service.record_usage(tdb, owner_ctx, tokens=7, cost_usd=0, seconds=0)
    tdb.expire_all()
    b = service.list_budgets(tdb, owner_ctx)[0]
    assert b.used_tokens == 7 and b.window_start == datetime(2026, 1, 2, tzinfo=UTC)


def test_monthly_window(tdb, owner_ctx):
    clock.set_clock(lambda: datetime(2026, 1, 31, 12, tzinfo=UTC))
    _mk(tdb, owner_ctx, period="month", max_tokens=10)
    service.record_usage(tdb, owner_ctx, tokens=10, cost_usd=0, seconds=0)
    clock.set_clock(lambda: datetime(2026, 2, 1, 0, 1, tzinfo=UTC))
    assert service.check(tdb, owner_ctx, tokens=10).allowed


def test_disabled_ignored_and_update_clear(tdb, owner_ctx):
    b = _mk(tdb, owner_ctx, max_tokens=1, max_cost_usd=5)
    service.update_budget(tdb, owner_ctx, b.id, BudgetUpdate(enabled=False))
    assert service.check(tdb, owner_ctx, tokens=999).allowed
    service.update_budget(tdb, owner_ctx, b.id, BudgetUpdate.model_validate({"max_tokens": None, "enabled": True}))
    out = service.list_budgets(tdb, owner_ctx)[0]
    assert out.max_tokens is None and out.max_cost_usd == 5
    with pytest.raises(ValidationFailed):  # would remove the last limit
        service.update_budget(tdb, owner_ctx, b.id, BudgetUpdate.model_validate({"max_cost_usd": None}))


def test_validation(tdb, owner_ctx):
    with pytest.raises(ValidationFailed):
        _mk(tdb, owner_ctx)  # no limit
    with pytest.raises(ValidationFailed):
        _mk(tdb, owner_ctx, scope="user", max_tokens=1)  # no scope_id
    with pytest.raises(ValidationFailed):
        _mk(tdb, owner_ctx, scope="task", scope_id=uuid.uuid4(), period="day", max_tokens=1)
    with pytest.raises(ValidationFailed):
        _mk(tdb, owner_ctx, scope_id=uuid.uuid4(), max_tokens=1)  # tenant with scope_id
    _mk(tdb, owner_ctx, max_tokens=1)
    with pytest.raises(Conflict):
        _mk(tdb, owner_ctx, max_tokens=2)
    with pytest.raises(ValidationFailed):
        service.check(tdb, owner_ctx, tokens=-1)


def test_tenant_isolation(db, make_ctx, tenant_a, tenant_b):
    a, b = make_ctx(["owner"]), make_ctx(["owner"], tenant_id=tenant_b)
    db.info["tenant_id"] = tenant_a
    bud = _mk(db, a, max_tokens=1)
    db.info["tenant_id"] = tenant_b
    assert service.list_budgets(db, b) == []
    assert service.check(db, b, tokens=100).allowed  # A's budget does not apply to B
    service.record_usage(db, b, tokens=5, cost_usd=0, seconds=0)
    with pytest.raises(NotFound):
        service.update_budget(db, b, bud.id, BudgetUpdate(enabled=False))
    with pytest.raises(NotFound):
        service.delete_budget(db, b, bud.id)
    db.info["tenant_id"] = tenant_a
    assert service.list_budgets(db, a)[0].used_tokens == 0


def test_overview(tdb, owner_ctx):
    _mk(tdb, owner_ctx, max_tokens=100)
    service.record_usage(tdb, owner_ctx, tokens=90, cost_usd=0.5, seconds=0)
    o = service.overview(tdb, owner_ctx)
    assert o == {"tokens_used_today": 90, "cost_usd_today": 0.5, "budgets_at_risk": 1}
