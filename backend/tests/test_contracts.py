"""Contract hygiene (no app needed): every route's schemas exist, permissions are catalogued, defaults sane."""

from __future__ import annotations

import importlib
import pkgutil

import aurora.contracts as contracts
from aurora.contracts.intelligence import (
    CancellationToken,
    Cancelled,
    ExecutionContext,
    IntelligenceModule,
    ModuleHealth,
    ModuleRequest,
    ModuleResult,
)
from aurora.contracts.rbac import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS, permissions_for_roles
from aurora.contracts.routes import ROUTES
from aurora.contracts.tasks import TERMINAL_STATUSES, TRANSITIONS, TaskStatus
from aurora.modules import MODULES


def test_all_contract_modules_import():
    for m in pkgutil.iter_modules(contracts.__path__):
        importlib.import_module(f"aurora.contracts.{m.name}")


def test_route_table_consistent():
    keys = [(r.method, r.path) for r in ROUTES]
    assert len(keys) == len(set(keys)), "duplicate route"
    mods = {m.name for m in MODULES}
    assert {r.module for r in ROUTES} <= mods
    for r in ROUTES:
        assert r.public or r.perm is None or r.perm in PERMISSIONS, r  # None+not public = any authed user
        assert not (r.sse and r.resp), r


def test_role_permissions():
    assert permissions_for_roles(["owner"]) == frozenset({"*"})
    assert "users:manage" not in DEFAULT_ROLE_PERMISSIONS["operator"]
    assert "chat:use" in DEFAULT_ROLE_PERMISSIONS["analyst"] and "chat:use" not in DEFAULT_ROLE_PERMISSIONS["viewer"]
    assert DEFAULT_ROLE_PERMISSIONS["admin"] == frozenset(PERMISSIONS)


def test_task_transitions_closed():
    assert set(TRANSITIONS) == set(TaskStatus)
    assert all(not TRANSITIONS[s] for s in (TaskStatus.succeeded, TaskStatus.cancelled))
    assert set(TaskStatus) >= TERMINAL_STATUSES


def test_intelligence_protocol_and_cancellation(make_ctx):
    class Echo:
        name, version, maturity = "echo", "0", "simulated"
        def initialize(self, config): ...
        def execute(self, ctx, request): return ModuleResult(ok=True, output=request.payload, simulated=True)
        def evaluate(self, ctx, cases): ...
        def health_check(self): return ModuleHealth(status="ok")
        def shutdown(self): ...
    assert isinstance(Echo(), IntelligenceModule)
    ctx = ExecutionContext(make_ctx(["analyst"]), cancel=CancellationToken())
    assert Echo().execute(ctx, ModuleRequest(operation="x", payload={"a": 1})).output == {"a": 1}
    ctx.cancel.cancel("stop")
    try:
        ctx.check()
        raise AssertionError("expected Cancelled")
    except Cancelled:
        pass


def test_contract_md_in_sync_with_routes():
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts" / "gen_contract_routes.py"
    spec = importlib.util.spec_from_file_location("gen_contract_routes", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import sys
    old = sys.argv
    sys.argv = [str(script), "--check"]
    try:
        assert mod.main() == 0, "docs/CONTRACT.md route tables are stale: run `make contract`"
    finally:
        sys.argv = old
