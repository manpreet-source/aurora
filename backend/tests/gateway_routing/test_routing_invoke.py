from __future__ import annotations

import uuid

import pytest
from aurora.contracts.gateway import (
    ChatMessage,
    ModelCreate,
    ModelInfo,
    ProviderKind,
    ResolveIn,
    RoutingPolicyUpdate,
    RoutingStrategy,
)
from aurora.errors import BadRequest, BudgetExceeded, Conflict, NotFound, Unavailable, UpstreamError
from aurora.gateway_providers.adapters.http import ProviderError
from aurora.gateway_routing import circuit, integrations, invoke, service
from aurora.gateway_routing.models import UsageRow
from sqlalchemy import select

from .conftest import FakeAdapter, FakeBackend

MSGS = [ChatMessage(role="user", content="hello there")]


@pytest.fixture
def ctx(owner_ctx, db):  # type: ignore[no-untyped-def]
    db.info["tenant_id"] = owner_ctx.tenant_id
    return owner_ctx


def reg(db, ctx, provider, name="m1", **kw):  # type: ignore[no-untyped-def]
    out = service.create_model(db, ctx, ModelCreate(provider_id=provider.id, name=name, **kw))
    db.commit()
    return out


@pytest.fixture
def setup(backend: FakeBackend, db, ctx):  # type: ignore[no-untyped-def]
    local, la = backend.add("ollama", base_url="http://localhost:11434/v1")
    cloud, ca = backend.add("cloudco", base_url="https://api.example.com/v1")
    sim, sa = backend.add("fallback", kind=ProviderKind.local_fallback, base_url=None)
    ml = reg(db, ctx, local, "llama", input_cost_per_1k=0.0, output_cost_per_1k=0.0, capabilities=["chat", "code"])
    mc = reg(db, ctx, cloud, "big", input_cost_per_1k=0.01, output_cost_per_1k=0.02, capabilities=["chat"])
    ms = reg(db, ctx, sim, "sim", capabilities=["chat"])
    return {"ml": ml, "mc": mc, "ms": ms, "adapters": {"local": la, "cloud": ca, "sim": sa}}


def test_local_first_and_simulated_last(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    d = service.route(db, ctx, ResolveIn())
    assert d.model_id == setup["ml"].id and d.fallbacks == [setup["mc"].id, setup["ms"].id]
    assert not d.simulated


def test_cost_strategy_and_quality_preference(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    service.update_policy(db, ctx, RoutingPolicyUpdate(strategy=RoutingStrategy.quality,
                                                       preference=[setup["mc"].id, setup["ml"].id]))
    assert service.route(db, ctx, ResolveIn()).model_id == setup["mc"].id
    service.update_policy(db, ctx, RoutingPolicyUpdate(strategy=RoutingStrategy.cost))
    assert service.route(db, ctx, ResolveIn()).model_id == setup["ml"].id
    service.update_policy(db, ctx, RoutingPolicyUpdate(default_model_id=setup["mc"].id))
    assert service.route(db, ctx, ResolveIn()).model_id == setup["mc"].id  # tenant default goes first


def test_task_type_prefers_capability_match(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    service.update_policy(db, ctx, RoutingPolicyUpdate(strategy=RoutingStrategy.cost,
                                                       preference=[setup["mc"].id]))
    d = service.route(db, ctx, ResolveIn(task_type="code"))
    assert d.model_id == setup["ml"].id and "task_type=code" in d.reason


def test_capability_and_context_filters(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(Unavailable):
        service.route(db, ctx, ResolveIn(capabilities=["vision"]))
    service.update_model(db, ctx, setup["ml"].id, service.ModelUpdate(context_window=2000))  # type: ignore[attr-defined]
    ids = {service.route(db, ctx, ResolveIn(min_context_window=10_000, capabilities=["chat"])).model_id}
    assert setup["ml"].id not in ids


def test_explicit_model_has_no_fallbacks_and_is_validated(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    d = service.route(db, ctx, ResolveIn(requested_model_id=setup["mc"].id))
    assert d.model_id == setup["mc"].id and d.fallbacks == []
    with pytest.raises(NotFound):
        service.route(db, ctx, ResolveIn(requested_model_id=uuid.uuid4()))
    with pytest.raises(BadRequest):
        service.route(db, ctx, ResolveIn(requested_model_id=setup["mc"].id, capabilities=["code"]))
    service.update_model(db, ctx, setup["mc"].id, service.ModelUpdate(enabled=False))  # type: ignore[attr-defined]
    with pytest.raises(Conflict):
        service.route(db, ctx, ResolveIn(requested_model_id=setup["mc"].id))


def test_simulated_fallback_flag(db, backend, ctx) -> None:  # type: ignore[no-untyped-def]
    sim, _ = backend.add("fallback", kind=ProviderKind.local_fallback, base_url=None)
    ms = reg(db, ctx, sim, "sim")
    d = service.route(db, ctx, ResolveIn())
    assert d.model_id == ms.id and d.simulated and "simulated" in d.reason
    service.update_policy(db, ctx, RoutingPolicyUpdate(allow_simulated_fallback=False))
    with pytest.raises(Unavailable):
        service.route(db, ctx, ResolveIn())


def test_open_circuit_is_skipped(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    for _ in range(3):
        circuit.record_failure(db, ctx.tenant_id, setup["ml"].provider_id, "down")
    d = service.route(db, ctx, ResolveIn())
    assert d.model_id == setup["mc"].id and "circuit open" in d.reason
    models = {m.id: m for m in service.list_models(db, ctx)}
    assert models[setup["ml"].id].health.value == "down"


def test_complete_success_records_usage_and_cost(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    service.update_policy(db, ctx, RoutingPolicyUpdate(default_model_id=setup["mc"].id))
    res, dec = invoke.complete(db, ctx, MSGS, conversation_id=uuid.uuid4())
    assert res.text == "ok" and dec.model_id == setup["mc"].id and not res.simulated
    row = db.execute(select(UsageRow)).scalar_one()
    assert row.ok and row.prompt_tokens == 10 and row.completion_tokens == 5 and not row.tokens_estimated
    assert row.cost_usd == pytest.approx((10 * 0.01 + 5 * 0.02) / 1000)
    assert row.conversation_id is not None and row.user_id == ctx.user_id


def test_retry_then_success_without_fallback(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    a = setup["adapters"]["local"]
    a.complete_script = [UpstreamError("blip"), "recovered"]
    res, dec = invoke.complete(db, ctx, MSGS)
    assert res.text == "recovered" and dec.model_id == setup["ml"].id and a.calls == 2
    assert circuit.snapshot(db, ctx.tenant_id, setup["ml"].provider_id).consecutive_failures == 0


def test_non_retryable_4xx_is_not_retried(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    a = setup["adapters"]["local"]
    a.complete_script = [ProviderError("bad", retryable=False, upstream_status=400)]
    res, dec = invoke.complete(db, ctx, MSGS)
    assert a.calls == 1 and dec.model_id == setup["mc"].id and "fallback" in dec.reason


def test_fallback_chain_and_failure_rows(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    setup["adapters"]["local"].complete_script = [UpstreamError("x")] * 2
    setup["adapters"]["cloud"].complete_script = [UpstreamError("y")] * 2
    res, dec = invoke.complete(db, ctx, MSGS)
    assert res.simulated and res.label and dec.model_id == setup["ms"].id
    rows = db.execute(select(UsageRow).order_by(UsageRow.created_at)).scalars().all()
    assert [r.ok for r in rows].count(False) == 2 and rows[-1].simulated and rows[-1].ok


def test_all_fail_raises_and_trips_breaker(db, backend, ctx) -> None:  # type: ignore[no-untyped-def]
    p, a = backend.add("only", base_url="http://localhost:1/v1")
    m = reg(db, ctx, p, "m")
    service.update_policy(db, ctx, RoutingPolicyUpdate(allow_simulated_fallback=False))
    a.complete_script = [UpstreamError("down")] * 10
    with pytest.raises(UpstreamError) as ei:
        invoke.complete(db, ctx, MSGS)
    assert ei.value.details and ei.value.details["attempts"][0]["model"] == "m"
    assert circuit.snapshot(db, ctx.tenant_id, p.id).consecutive_failures >= 2
    with pytest.raises(UpstreamError):
        invoke.complete(db, ctx, MSGS)
    assert circuit.snapshot(db, ctx.tenant_id, p.id).state.value == "open"
    calls = a.calls
    with pytest.raises(Unavailable):  # circuit open: planning refuses, upstream not touched
        invoke.complete(db, ctx, MSGS)
    assert a.calls == calls
    with pytest.raises(Unavailable):
        invoke.complete(db, ctx, MSGS, model_id=m.id)
    assert db.execute(select(UsageRow).where(UsageRow.ok.is_(False))).scalars().first() is not None


def test_budget_exceeded_blocks_before_upstream(db, ctx, setup, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def deny(*a, **k):  # type: ignore[no-untyped-def]
        raise BudgetExceeded("over")
    monkeypatch.setattr(integrations, "budget_check", deny)
    with pytest.raises(BudgetExceeded):
        invoke.complete(db, ctx, MSGS)
    assert all(a.calls == 0 for a in setup["adapters"].values())


def test_stop_is_checked_first(db, ctx, setup, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from aurora.errors import SystemStopped

    def stopped(*a, **k):  # type: ignore[no-untyped-def]
        raise SystemStopped("stop")
    monkeypatch.setattr(integrations, "assert_not_stopped", stopped)
    with pytest.raises(SystemStopped):
        invoke.stream(db, ctx, MSGS)
    assert all(a.calls == 0 for a in setup["adapters"].values())


def test_external_policy_denial_skips_cloud_unless_explicit(db, ctx, setup, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from aurora.errors import PolicyDenied
    seen: list[str] = []

    def gate(db_, ctx_, action, resource=None):  # type: ignore[no-untyped-def]
        seen.append(resource)
        raise PolicyDenied("no external")
    monkeypatch.setattr(integrations, "require_allowed", gate)
    setup["adapters"]["local"].complete_script = [UpstreamError("x")] * 2
    res, dec = invoke.complete(db, ctx, MSGS)  # local fails, cloud denied by policy -> simulated fallback
    assert dec.model_id == setup["ms"].id and seen == ["cloudco"] and setup["adapters"]["cloud"].calls == 0
    with pytest.raises(PolicyDenied):
        invoke.complete(db, ctx, MSGS, model_id=setup["mc"].id)


def test_stream_success_result_and_usage(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    rs = invoke.stream(db, ctx, MSGS)
    assert rs.decision.model_id == setup["ml"].id and rs.result is None
    text = "".join(c.delta for c in rs)
    assert text == "abc" and rs.result and rs.result.text == "abc" and rs.result.usage.total_tokens == 10
    assert rs.result.finish_reason == "stop"
    row = db.execute(select(UsageRow)).scalar_one()
    assert row.ok and row.completion_tokens == 3


def test_stream_close_cancels_upstream_and_records(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    rs = invoke.stream(db, ctx, MSGS)
    it = iter(rs)
    assert next(it).delta == "a"
    rs.close()
    assert setup["adapters"]["local"].closed == 1
    assert rs.result and rs.result.finish_reason == "cancelled" and rs.result.text == "a"
    row = db.execute(select(UsageRow)).scalar_one()
    assert row.ok and row.error == "cancelled"
    assert circuit.snapshot(db, ctx.tenant_id, setup["ml"].provider_id).consecutive_failures == 0


def test_stream_falls_back_before_first_chunk(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    setup["adapters"]["local"].stream_script = [UpstreamError("refused")]
    rs = invoke.stream(db, ctx, MSGS)
    text = "".join(c.delta for c in rs)
    assert text == "abc" and rs.decision.model_id == setup["mc"].id and "fallback" in rs.decision.reason
    assert circuit.snapshot(db, ctx.tenant_id, setup["ml"].provider_id).consecutive_failures == 1


def test_stream_error_after_output_is_raised_not_substituted(db, ctx, setup) -> None:  # type: ignore[no-untyped-def]
    setup["adapters"]["local"].stream_script = [["a", UpstreamError("cut")]]
    rs = invoke.stream(db, ctx, MSGS)
    got = []
    with pytest.raises(UpstreamError):
        for c in rs:
            got.append(c.delta)
    assert got == ["a"] and rs.result and rs.result.finish_reason == "error" and rs.result.text == "a"
    assert setup["adapters"]["cloud"].calls == 0
    assert db.execute(select(UsageRow).where(UsageRow.ok.is_(False))).scalar_one().error == "UpstreamError"


def test_discovery_adds_updates_and_reports_errors(db, backend, ctx) -> None:  # type: ignore[no-untyped-def]
    p1, a1 = backend.add("ollama", base_url="http://localhost:11434/v1")
    a1.models = [ModelInfo(name="x", context_window=4096), ModelInfo(name="y", capabilities=["chat", "code"])]
    p2, a2 = backend.add("broken")
    a2.list_error = UpstreamError("nope")
    backend.add("disabled", enabled=False)
    out = service.discover(db, ctx)
    assert (out.providers_checked, out.models_added, out.models_updated) == (2, 2, 0)
    assert out.errors == [{"provider": "broken", "error": "UpstreamError: nope"}]
    a1.models = [ModelInfo(name="x", context_window=8192)]
    out = service.discover(db, ctx)
    assert out.models_added == 0 and out.models_updated == 1
    x = next(m for m in service.list_models(db, ctx) if m.name == "x")
    assert x.context_window == 8192 and x.source == "discovered" and x.deployment_type == "local"


def test_delete_cleans_policy_and_builtin_protected(db, backend, ctx) -> None:  # type: ignore[no-untyped-def]
    p, _ = backend.add("o")
    m = reg(db, ctx, p, "m")
    service.update_policy(db, ctx, RoutingPolicyUpdate(default_model_id=m.id, preference=[m.id]))
    service.delete_model(db, ctx, m.id)
    pol = service.get_policy(db, ctx)
    assert pol.default_model_id is None and pol.preference == []
    adapter = FakeAdapter(ProviderKind.local_fallback, [ModelInfo(name="local-fallback-v1")])
    backend.add("fb", kind=ProviderKind.local_fallback, base_url=None, adapter=adapter)
    builtin = next(x for x in service.list_models(db, ctx) if x.source == "builtin")
    assert builtin.simulated and builtin.display_name.endswith("(simulated)")
    with pytest.raises(Conflict):
        service.delete_model(db, ctx, builtin.id)


def test_deployment_detection() -> None:
    from aurora.contracts.gateway import ProviderOut, ProviderStatus

    def p(url, kind=ProviderKind.openai_compatible, cfg=None):  # type: ignore[no-untyped-def]
        return ProviderOut(id=uuid.uuid4(), name="n", kind=kind, base_url=url, has_api_key=False, default_model=None,
                           enabled=True, status=ProviderStatus.healthy, simulated=False, config=cfg or {})
    assert service.deployment_of(p("http://192.168.1.5:8000/v1")) == "local"
    assert service.deployment_of(p("http://ollama:11434/v1")) == "local"
    assert service.deployment_of(p("https://api.openai.com/v1")) == "cloud"
    assert service.deployment_of(p("https://api.openai.com/v1", cfg={"deployment": "local"})) == "local"
    assert service.deployment_of(p(None, ProviderKind.anthropic)) == "cloud"
    assert service.deployment_of(p(None, ProviderKind.local_fallback)) == "simulated"
