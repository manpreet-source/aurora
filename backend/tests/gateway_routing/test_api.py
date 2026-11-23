"""HTTP-level tests: auth, RBAC, tenant isolation, validation, and an integration run with the real fallback."""

from __future__ import annotations

import uuid

import pytest
from aurora.contracts.gateway import ChatMessage, ModelInfo, ProviderKind
from aurora.errors import UpstreamError
from aurora.gateway_routing import integrations, invoke

from .conftest import FakeBackend


def _setup(backend: FakeBackend, client, name="ollama"):  # type: ignore[no-untyped-def]
    p, a = backend.add(name, base_url="http://localhost:11434/v1")
    a.models = [ModelInfo(name="llama", context_window=8192)]
    r = client.post("/api/v1/models", json={"provider_id": str(p.id), "name": "llama"})
    assert r.status_code == 201, r.text
    return p, a, r.json()


def test_crud_happy_path_and_validation(backend, authed_client) -> None:  # type: ignore[no-untyped-def]
    c = authed_client
    p, _, m = _setup(backend, c)
    assert m["provider_name"] == "ollama" and m["source"] == "manual" and m["deployment_type"] == "local"
    assert "api_key" not in str(m)
    assert c.get("/api/v1/models", params={"provider_id": str(p.id), "enabled": "true"}).json()[0]["id"] == m["id"]
    assert c.get("/api/v1/models", params={"capability": "vision"}).json() == []
    r = c.patch(f"/api/v1/models/{m['id']}", json={"enabled": False, "display_name": "Llama"})
    assert r.status_code == 200 and r.json()["enabled"] is False and r.json()["display_name"] == "Llama"
    assert c.post("/api/v1/models", json={"provider_id": str(p.id), "name": "llama"}).status_code == 409
    assert c.post("/api/v1/models", json={"provider_id": str(uuid.uuid4()), "name": "z"}).status_code == 422
    assert c.post("/api/v1/models", json={"provider_id": str(p.id), "name": "z", "bogus": 1}).status_code == 422
    assert c.patch(f"/api/v1/models/{m['id']}", json={"context_window": -1}).status_code == 422
    assert c.delete(f"/api/v1/models/{m['id']}").status_code == 204
    r = c.delete(f"/api/v1/models/{m['id']}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_rbac_denied_without_permissions(backend, authed_client, as_user, make_ctx) -> None:  # type: ignore[no-untyped-def]
    p, _, m = _setup(backend, authed_client)
    as_user(make_ctx(permissions={"models:read"}))
    c = authed_client
    assert c.get("/api/v1/models").status_code == 200
    for method, path, body in [("post", "/api/v1/models", {"provider_id": str(p.id), "name": "n"}),
                               ("patch", f"/api/v1/models/{m['id']}", {"enabled": False}),
                               ("delete", f"/api/v1/models/{m['id']}", None),
                               ("post", "/api/v1/models/discover", None),
                               ("post", f"/api/v1/models/{m['id']}/test", None),
                               ("put", "/api/v1/routing/policy", {"strategy": "cost"})]:
        r = getattr(c, method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied", (method, path)
    assert c.get("/api/v1/usage/summary").status_code == 403  # needs budgets:read
    as_user(make_ctx(permissions={"budgets:read"}))
    assert c.get("/api/v1/usage/summary").status_code == 200
    assert c.get("/api/v1/models").status_code == 403


def test_unauthenticated_is_rejected(client) -> None:  # type: ignore[no-untyped-def]
    assert client.get("/api/v1/models").status_code == 401


def test_tenant_isolation(backend, authed_client, as_user, make_ctx, tenant_b) -> None:  # type: ignore[no-untyped-def]
    c = authed_client
    _, _, m = _setup(backend, c)
    invoke_ctx = make_ctx(["owner"])
    assert c.put("/api/v1/routing/policy", json={"strategy": "cost"}).json()["strategy"] == "cost"
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get("/api/v1/models").json() == []
    assert c.patch(f"/api/v1/models/{m['id']}", json={"enabled": False}).status_code == 404
    assert c.delete(f"/api/v1/models/{m['id']}").status_code == 404
    assert c.post(f"/api/v1/models/{m['id']}/test").status_code == 404
    assert c.get("/api/v1/routing/policy").json()["strategy"] == "local_first"
    assert c.put("/api/v1/routing/policy", json={"default_model_id": m["id"]}).status_code == 422
    assert c.post("/api/v1/routing/resolve", json={"requested_model_id": m["id"]}).status_code == 404
    assert c.get("/api/v1/usage/summary").json()["totals"]["requests"] == 0
    assert invoke_ctx.tenant_id != tenant_b


def test_discover_and_test_connection(backend, authed_client) -> None:  # type: ignore[no-untyped-def]
    c = authed_client
    p, a, m = _setup(backend, c)
    a.models = [ModelInfo(name="llama"), ModelInfo(name="qwen")]
    broken, ba = backend.add("broken")
    ba.list_error = UpstreamError("refused")
    r = c.post("/api/v1/models/discover")
    assert r.status_code == 200
    body = r.json()
    assert body["models_added"] == 1 and body["errors"] == [{"provider": "broken", "error": "UpstreamError: refused"}]
    ok = c.post(f"/api/v1/models/{m['id']}/test").json()
    assert ok["ok"] is True and ok["models_found"] == 2 and ok["latency_ms"] is not None
    a.models = [ModelInfo(name="other")]
    bad = c.post(f"/api/v1/models/{m['id']}/test").json()
    assert bad["ok"] is False and "not listed" in bad["detail"]
    a.list_error = UpstreamError("down")
    assert c.post(f"/api/v1/models/{m['id']}/test").json()["ok"] is False


def test_policy_resolve_circuits_and_usage(backend, authed_client, db, owner_ctx) -> None:  # type: ignore[no-untyped-def]
    c = authed_client
    p, a, m = _setup(backend, c)
    pol = c.put("/api/v1/routing/policy", json={"strategy": "quality", "preference": [m["id"]],
                                                "default_model_id": m["id"]}).json()
    assert pol["strategy"] == "quality" and pol["preference"] == [m["id"]] and pol["allow_simulated_fallback"]
    assert c.put("/api/v1/routing/policy", json={"strategy": "nonsense"}).status_code == 422
    assert c.get("/api/v1/routing/policy").json() == pol
    d = c.post("/api/v1/routing/resolve", json={"task_type": "chat"}).json()
    assert d["model_id"] == m["id"] and d["simulated"] is False and d["provider_kind"] == "openai_compatible"
    circuits = c.get("/api/v1/routing/circuits").json()
    assert circuits[0]["state"] == "closed" and circuits[0]["provider_name"] == "ollama"

    db.info["tenant_id"] = owner_ctx.tenant_id
    for _ in range(2):
        invoke.complete(db, owner_ctx, [ChatMessage(role="user", content="hi")])
    a.complete_script = [UpstreamError("x")] * 20
    with pytest.raises(UpstreamError):  # explicit model: no fallback
        invoke.complete(db, owner_ctx, [ChatMessage(role="user", content="hi")], model_id=m["id"])
    s = c.get("/api/v1/usage/summary", params={"group_by": "model"}).json()
    assert s["totals"]["requests"] == 3 and s["totals"]["errors"] == 1 and s["buckets"][0]["key"] == "llama"
    assert s["totals"]["prompt_tokens"] == 20 and s["simulated_requests"] == 0
    assert s["totals"]["p95_latency_ms"] is not None
    assert c.get("/api/v1/usage/summary", params={"group_by": "day"}).json()["buckets"][0]["requests"] == 3
    assert c.get("/api/v1/usage/summary", params={"group_by": "bogus"}).status_code == 422
    ts = c.get("/api/v1/usage/timeseries", params={"days": 3}).json()
    assert len(ts) == 3 and ts[-1]["requests"] == 3 and ts[-1]["tokens"] == 30 and ts[0]["requests"] == 0
    assert c.get("/api/v1/usage/timeseries", params={"days": 91}).status_code == 422
    assert c.get("/api/v1/routing/circuits").json()[0]["consecutive_failures"] >= 1


def test_overview_contributors(backend, authed_client, db, owner_ctx) -> None:  # type: ignore[no-untyped-def]
    from aurora import registry
    from aurora.contracts.system import ModelsSection, UsageSection
    _setup(backend, authed_client)
    contrib = registry.overview_contributors()
    db.info["tenant_id"] = owner_ctx.tenant_id
    m = ModelsSection(**contrib["models"](db, owner_ctx))
    assert m.providers_total == 1 and m.models_enabled == 1 and not m.simulated_only
    assert UsageSection(**contrib["usage_24h"](db, owner_ctx)).requests == 0


def test_real_fallback_provider_end_to_end(authed_client, db, owner_ctx) -> None:  # type: ignore[no-untyped-def]
    """No fakes: the seeded deterministic fallback appears as a builtin, labelled, simulated model."""
    assert integrations.providers().__class__.__name__ == "_DefaultBackend"
    c = authed_client
    ms = c.get("/api/v1/models").json()
    assert ms and all(m["simulated"] and m["source"] == "builtin" for m in ms)
    d = c.post("/api/v1/routing/resolve", json={}).json()
    assert d["simulated"] is True and d["provider_kind"] == ProviderKind.local_fallback.value
    db.info["tenant_id"] = owner_ctx.tenant_id
    res, dec = invoke.complete(db, owner_ctx, [ChatMessage(role="user", content="hello")])
    assert res.simulated and res.label and dec.simulated
    rs = invoke.stream(db, owner_ctx, [ChatMessage(role="user", content="hello")])
    assert "".join(ch.delta for ch in rs) and rs.result and rs.result.simulated
    s = c.get("/api/v1/usage/summary").json()
    assert s["totals"]["requests"] == 2 and s["simulated_requests"] == 2
    assert c.delete(f"/api/v1/models/{ms[0]['id']}").status_code == 409
    c.put("/api/v1/routing/policy", json={"allow_simulated_fallback": False})
    assert c.post("/api/v1/routing/resolve", json={}).status_code == 503
