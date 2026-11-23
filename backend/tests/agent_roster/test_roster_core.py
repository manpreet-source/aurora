"""Roster listing, seeding, access control, scope enforcement, limits, run tracking, service registration."""

from __future__ import annotations

import importlib
import uuid
from types import SimpleNamespace

import pytest
from aurora import registry
from aurora.agent_roster import ports, service
from aurora.agent_roster.env import AgentDenied
from aurora.audit.models import AuditEvent
from aurora.contracts.agent_registry import AGENT_SCOPES
from aurora.contracts.agent_roster import ROSTER, ROSTER_KEYS
from aurora.contracts.protocols import SERVICE_AGENT_RUNTIME, AgentRuntime
from aurora.errors import BadRequest, NotFound
from sqlalchemy import select

from .conftest import narrow


def test_roster_is_the_twelve_contract_agents_with_valid_scopes():
    assert len(ROSTER) == 12 and len(set(ROSTER_KEYS)) == 12
    for spec in ROSTER:
        assert set(spec.scopes) <= set(AGENT_SCOPES)
        assert service.seed_payload(spec).key == spec.key  # validates against AgentCreate
    sup = service.seed_payload(next(r for r in ROSTER if r.key == "supervisor"))
    assert sup.tool_allowlist == [] and "delegate" in sup.scopes


def test_every_handler_path_is_importable():
    from aurora.agent_roster.handlers import HANDLER_PATHS

    assert set(HANDLER_PATHS) == set(ROSTER_KEYS)
    for path in HANDLER_PATHS.values():
        mod, fn = path.rsplit(".", 1)
        assert callable(getattr(importlib.import_module(mod), fn))


def test_seed_is_idempotent_enables_and_audits(tdb, owner_ctx, fake_registry):
    first = service.seed(tdb, owner_ctx)
    assert sorted(first.created) == sorted(ROSTER_KEYS) and first.existing == []
    second = service.seed(tdb, owner_ctx)
    assert second.created == [] and sorted(second.existing) == sorted(ROSTER_KEYS)
    assert len(fake_registry.defs) == 12
    assert all(d.status == "enabled" and d.builtin for d in fake_registry.defs.values())
    mem = fake_registry.defs[(owner_ctx.tenant_id, "planning")]
    assert mem.tool_allowlist == []  # no tools.execute scope => no gateway allowlist
    assert fake_registry.defs[(owner_ctx.tenant_id, "researcher")].tool_allowlist
    n = tdb.execute(select(AuditEvent).where(AuditEvent.action == "agent_roster.seed")).scalars().all()
    assert len(n) == 2


def test_listing_reports_unseeded_then_seeded(tdb, owner_ctx, fake_registry):
    assert all(not e.seeded and not e.enabled for e in service.list_roster(tdb, owner_ctx))
    service.seed(tdb, owner_ctx)
    entries = service.list_roster(tdb, owner_ctx)
    assert all(e.seeded and e.enabled and e.maturity.value == "partial" for e in entries)
    narrow(fake_registry, owner_ctx, "memory", status="disabled")
    assert next(e for e in service.list_roster(tdb, owner_ctx) if e.key == "memory").enabled is False


def test_unseeded_or_disabled_agent_is_denied_without_running(tdb, owner_ctx, fake_registry, stub_llm):
    r = service.RUNTIME.invoke(tdb, owner_ctx, "reasoning", "2+2?")
    assert r.status == "denied" and "not seeded" in (r.error or "")
    service.seed(tdb, owner_ctx)
    narrow(fake_registry, owner_ctx, "reasoning", status="disabled")
    r = service.RUNTIME.invoke(tdb, owner_ctx, "reasoning", "2+2?")
    assert r.status == "denied" and stub_llm.calls == []


def test_unknown_agent_and_bad_input(tdb, owner_ctx, seeded):
    with pytest.raises(NotFound):
        service.RUNTIME.invoke(tdb, owner_ctx, "nope", "x")
    with pytest.raises(BadRequest):
        service.RUNTIME.invoke(tdb, owner_ctx, "reasoning", "   ")


def test_definition_can_narrow_scopes_but_never_widen(tdb, owner_ctx, seeded, stub_llm, run):
    narrow(seeded, owner_ctx, "reasoning", scopes=[s for s in AGENT_SCOPES])  # admin grants everything
    stub_llm.script(["ANSWER: 4"])
    r = run("reasoning", "q")
    assert r.status == "succeeded"
    env = service.RUNTIME._env(tdb, owner_ctx, next(s for s in ROSTER if s.key == "reasoning"),
                               seeded.defs[(owner_ctx.tenant_id, "reasoning")], uuid.uuid4(), None, None, 0.0)
    assert "sandbox.run" not in env.scopes and "delegate" not in env.scopes
    narrow(seeded, owner_ctx, "reasoning", scopes=["memory.read"])  # model.complete removed
    stub_llm.calls.clear()
    r = run("reasoning", "q")
    assert r.status == "denied" and stub_llm.calls == []


def test_user_rbac_is_also_required(tdb, make_ctx, seeded, source, stub_llm):
    ctx = make_ctx(permissions={"agents:run"})  # no research:source / memory:read
    r = service.RUNTIME.invoke(tdb, ctx, "researcher", "graphene")
    assert r.status == "denied" and "research:source" in (r.error or "")
    assert stub_llm.calls == []


def test_tool_not_in_allowlist_is_denied(tdb, owner_ctx, seeded, gateway):
    spec = next(s for s in ROSTER if s.key == "reasoning")
    env = service.RUNTIME._env(tdb, owner_ctx, spec, seeded.defs[(owner_ctx.tenant_id, "reasoning")],
                               uuid.uuid4(), None, None, 0.0)
    with pytest.raises(AgentDenied):
        env.tool("web_fetch", {"url": "https://x.test"})  # not a reasoning tool
    assert gateway.calls == []
    env.allowlist = frozenset()
    with pytest.raises(AgentDenied):
        env.tool("calculator", {"expression": "1 + 1"})


def test_tool_call_limit_yields_limit_exceeded(owner_ctx, seeded, gateway, stub_llm, run):
    narrow(seeded, owner_ctx, "reasoning", max_tool_calls=1)
    stub_llm.script(["CALC: 1 + 1\nCALC: 2 * 3\nANSWER: 6"])
    r = run("reasoning", "q")
    assert r.status == "limit_exceeded" and "limit" in (r.error or "")
    assert len(gateway.calls) == 1 and r.tool_calls == 1


def test_model_failure_is_isolated(owner_ctx, seeded, stub_llm, run):
    from aurora.errors import UpstreamError

    stub_llm.fail_with = UpstreamError("all models failed")
    r = run("reasoning", "q")
    assert r.status == "failed" and "upstream" in (r.error or "")
    assert r.simulated is False


def test_unavailable_dependency_is_reported_not_faked(owner_ctx, seeded, stub_llm, run):
    from aurora.contracts.protocols import SERVICE_TOOL_GATEWAY

    registry.unregister_service(SERVICE_TOOL_GATEWAY)
    stub_llm.script(["CALC: 1 + 1\nANSWER: 2"])
    r = run("reasoning", "q")  # no tool gateway registered
    assert r.status == "failed" and "unavailable" in (r.error or "")


def test_invocation_is_recorded_audited_and_tenant_isolated(tdb, owner_ctx, make_ctx, tenant_b, seeded, stub_llm, run):
    from aurora.agent_roster.models import RosterInvocation

    stub_llm.script(["ANSWER: 4"])
    seen: list[dict] = []
    registry.subscribe("agent.run_finished", lambda e, p: seen.append(p))
    r = run("reasoning", "secret question")
    row = tdb.execute(select(RosterInvocation)).scalars().one()
    assert row.run_id == r.run_id and row.status == "succeeded" and row.simulated is True
    assert "secret" not in str(row.__dict__) and row.input_chars == len("secret question")
    assert any(p["run_id"] == str(r.run_id) for p in seen)
    ev = tdb.execute(select(AuditEvent).where(AuditEvent.action == "agent_roster.invoke")).scalars().one()
    assert ev.outcome == "success"
    tdb.info["tenant_id"] = tenant_b
    assert tdb.execute(select(RosterInvocation)).scalars().all() == []
    assert make_ctx(tenant_id=tenant_b).tenant_id == tenant_b


def test_stub_provider_marks_output_simulated(owner_ctx, seeded, stub_llm, run):
    stub_llm.script(["ANSWER: 4"])
    r = run("reasoning", "q")
    assert r.simulated is True and "not an LLM" in (r.provider_label or "")
    assert "summary" in r.output and "confidence" in r.output and r.output["confidence"] is None


def test_prompt_precedence_active_config_over_definition(tdb, owner_ctx, seeded, stub_llm, run, monkeypatch):
    monkeypatch.setattr(ports, "active_prompt", lambda db, tid, key: "RELEASED PROMPT")
    stub_llm.script(["ANSWER: 1"])
    run("reasoning", "q")
    assert "RELEASED PROMPT" in stub_llm.calls[0][0].content
    assert "never invent" in stub_llm.calls[0][0].content.lower()  # preamble is not overridable


def test_run_tracking_uses_agent_messages(tdb, owner_ctx, seeded, stub_llm, run, monkeypatch):
    """With agent_messages present each invoke counts a step on the run; limits come from there."""
    steps: list[uuid.UUID] = []
    created: list[uuid.UUID] = []
    finished: list[tuple] = []
    rid = uuid.uuid4()
    monkeypatch.setattr(ports, "create_run", lambda db, ctx, goal, entry_agent, simulated=False: created.append(rid) or rid)
    monkeypatch.setattr(ports, "record_step", lambda db, ctx, r: steps.append(r) or True)
    monkeypatch.setattr(ports, "finish_run", lambda db, ctx, r, st, err, simulated=False: finished.append((r, st)))
    stub_llm.script(["ANSWER: 1"])
    r = run("reasoning", "q")
    assert r.run_id == rid and steps == [rid] and finished == [(rid, "succeeded")]
    # attaching to an existing run: counted, not finished by us
    r2 = run("reasoning", "q2", run_id=rid)
    assert r2.run_id == rid and len(steps) == 2 and len(finished) == 1


def test_run_limit_from_agent_messages_maps_to_limit_exceeded(owner_ctx, seeded, stub_llm, run, monkeypatch):
    from aurora.errors import AppError

    class RunLimitExceeded(AppError):
        status_code, code = 409, "agent_limit_exceeded"

    def boom(db, ctx, r):
        raise RunLimitExceeded("Run limit exceeded: max_steps")

    monkeypatch.setattr(ports, "record_step", boom)
    r = run("reasoning", "q", run_id=uuid.uuid4())
    assert r.status == "limit_exceeded" and stub_llm.calls == []


def test_unknown_run_is_404(owner_ctx, seeded, run, monkeypatch):
    def nf(db, ctx, r):
        raise NotFound("run")

    monkeypatch.setattr(ports, "record_step", nf)
    with pytest.raises(NotFound):
        run("reasoning", "q", run_id=uuid.uuid4())


def test_cancelled_token_stops_the_agent(owner_ctx, seeded, stub_llm, run):
    from aurora.contracts.intelligence import CancellationToken

    tok = CancellationToken()
    tok.cancel("user stop")
    r = run("reasoning", "q", cancel=tok)
    assert r.status == "limit_exceeded" and "cancelled" in (r.error or "") and stub_llm.calls == []


def test_hook_registers_agent_runtime_service(app, client):
    svc = registry.get_service(SERVICE_AGENT_RUNTIME)
    assert svc is not None and isinstance(svc, AgentRuntime)
    assert isinstance(SimpleNamespace(), object)
