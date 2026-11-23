"""Seeding and invocation against the REAL agent_registry / agent_messages services (SQLite), stubbed model."""

from __future__ import annotations

import pytest
from aurora.agent_roster import ports, service
from aurora.contracts.agent_roster import ROSTER_KEYS


@pytest.fixture
def real(tdb, owner_ctx):
    if not ports.registry_available():
        pytest.skip("agent_registry not loaded")
    return tdb, owner_ctx


def test_seed_into_real_registry_is_idempotent_and_enabled(real):
    db, ctx = real
    first = service.seed(db, ctx)
    assert sorted(first.created) == sorted(ROSTER_KEYS)
    assert service.seed(db, ctx).created == []
    entries = service.list_roster(db, ctx)
    assert all(e.seeded and e.enabled for e in entries)
    from aurora.agent_registry import service as reg

    sup = reg.get_by_key(db, ctx.tenant_id, "supervisor")
    assert sup.builtin and "researcher" in sup.collaboration.may_delegate_to
    assert reg.get_by_key(db, ctx.tenant_id, "planning").tool_allowlist == []


def test_invoke_against_real_registry_and_run_tracking(real, stub_llm):
    from aurora import registry
    from aurora.agent_messages.seams import SERVICE_DIRECTORY, AgentInfo

    db, ctx = real
    service.seed(db, ctx)

    class Directory:  # the agent_messages seam; no module registers it yet, so a local stub stands in
        def lookup(self, db, ctx):
            return {k: AgentInfo(True, frozenset()) for k in ROSTER_KEYS}

    registry.register_service(SERVICE_DIRECTORY, Directory())
    stub_llm.script(["ANSWER: 4"])
    r = service.RUNTIME.invoke(db, ctx, "reasoning", "2+2?")
    assert r.status == "succeeded"
    from aurora.agent_messages import service as msgs

    run = msgs.get_run(db, ctx, r.run_id)  # a real tracked single-agent run
    assert run.entry_agent == "reasoning" and run.status.value == "succeeded" and run.counters.steps == 1
    r2 = service.RUNTIME.invoke(db, ctx, "reasoning", "again", run_id=r.run_id)
    assert r2.status == "limit_exceeded"  # the run is finished: no more steps are accepted
    registry.unregister_service(SERVICE_DIRECTORY)


def test_real_app_registers_directory_and_runs_are_tracked(real, stub_llm):
    from aurora.agent_messages import service as msgs

    db, ctx = real
    service.seed(db, ctx)
    stub_llm.script(["ANSWER: 4"])
    r = service.RUNTIME.invoke(db, ctx, "reasoning", "2+2?")
    assert r.status == "succeeded" and not any("run tracking unavailable" in n for n in r.output.get("notes", []))
    assert msgs.get_run(db, ctx, r.run_id).entry_agent == "reasoning"


def test_without_agent_directory_runs_are_untracked_but_reported(real, stub_llm):
    from aurora import registry
    from aurora.agent_messages.seams import SERVICE_DIRECTORY

    db, ctx = real
    registry.unregister_service(SERVICE_DIRECTORY)
    service.seed(db, ctx)
    stub_llm.script(["ANSWER: 4"])
    r = service.RUNTIME.invoke(db, ctx, "reasoning", "2+2?")
    assert r.status == "succeeded" and any("run tracking unavailable" in n for n in r.output.get("notes", []))


def test_crash_isolated_to_savepoint_keeps_run_row(real, stub_llm, monkeypatch):
    from aurora.agent_messages import service as msgs

    db, ctx = real
    service.seed(db, ctx)

    def boom(env, text, c):  # noqa: ANN001, ANN202
        raise RuntimeError("x")

    monkeypatch.setitem(service.HANDLERS, "reasoning", boom)
    r = service.RUNTIME.invoke(db, ctx, "reasoning", "q")
    assert r.status == "failed"
    assert msgs.get_run(db, ctx, r.run_id).entry_agent == "reasoning"  # run row survives the crash


def test_supervisor_delegation_writes_edges_and_honours_registry(real, stub_llm):
    from aurora.agent_messages import service as msgs

    db, ctx = real
    service.seed(db, ctx)
    stub_llm.script(["1. [reasoning] Work it out | after: none", "ANSWER: 4", "Synthesis"])
    r = service.RUNTIME.invoke(db, ctx, "supervisor", "solve")
    assert r.status == "succeeded", r.error
    g = msgs.graph(db, ctx, r.run_id)
    assert any(e.from_agent == "supervisor" and e.to_agent == "reasoning" for e in g.edges)
    # narrowing may_delegate_to in the registry takes effect at runtime
    from aurora.agent_registry import service as reg
    from aurora.contracts.agent_registry import AgentUpdate, CollaborationRules

    sup = reg.get_by_key(db, ctx.tenant_id, "supervisor")
    reg.update_agent(db, ctx, sup.id, AgentUpdate(collaboration=CollaborationRules(may_delegate_to=["researcher"])))
    db.commit()
    stub_llm.script(["1. [reasoning] Work it out | after: none", "Synthesis"])
    r2 = service.RUNTIME.invoke(db, ctx, "supervisor", "solve again")
    d = [x for x in r2.output.get("delegations", []) if x.get("agent") == "reasoning" and x.get("step")]
    assert d and d[0]["status"] == "rejected_scope"
