from __future__ import annotations

import uuid

import httpx
import pytest
from aurora.contracts.integrations import IntegrationStatus as S
from aurora.integrations import probes, service

BASE = "/api/v1/integrations"
KEYS = {"database", "postgres", "redis", "object_storage", "llm_providers", "ollama", "vllm", "docker", "gpu"}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    monkeypatch.delenv("AURORA_REDIS_URL", raising=False)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    probes.set_transport(httpx.MockTransport(refuse))
    yield
    probes.set_transport(None)


def test_module_loaded(app):
    st = {m.name: m.status for m in app.state.module_status}
    assert st["integrations"] == "loaded"


def test_list_all_honest(authed_client):
    r = authed_client.get(BASE)
    assert r.status_code == 200, r.text
    by = {i["key"]: i for i in r.json()}
    assert set(by) == KEYS
    assert by["database"]["status"] == "connected"
    assert by["postgres"]["status"] == "not_configured"  # sqlite in tests
    assert by["redis"]["status"] == "not_configured"
    assert by["object_storage"]["status"] == "planned" and by["object_storage"]["testable"] is False
    assert by["ollama"]["status"] == "unavailable"
    assert by["vllm"]["status"] == "not_configured"
    assert by["llm_providers"]["status"] in ("not_configured", "unavailable", "connected", "degraded", "error")


def test_get_one_and_unknown(authed_client):
    assert authed_client.get(f"{BASE}/database").json()["key"] == "database"
    r = authed_client.get(f"{BASE}/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_test_endpoint_and_audit(authed_client):
    r = authed_client.post(f"{BASE}/database/test")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] is True and b["status"] == "connected" and b["latency_ms"] is not None
    r = authed_client.post(f"{BASE}/ollama/test")
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["status"] == "unavailable"
    r = authed_client.post(f"{BASE}/object_storage/test")
    assert r.json()["status"] == "planned" and r.json()["ok"] is False and r.json()["latency_ms"] is None
    assert authed_client.post(f"{BASE}/nope/test").status_code == 404
    ev = authed_client.get("/api/v1/audit/events")
    if ev.status_code == 200:
        body = ev.json()
        items = body["items"] if isinstance(body, dict) else body
        assert any(e["action"] == "integration.test" for e in items)


def test_rbac(client, as_user, make_ctx):
    as_user(make_ctx(permissions={"integrations:read"}))
    assert client.get(BASE).status_code == 200
    r = client.post(f"{BASE}/database/test")
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    as_user(make_ctx(permissions={"integrations:test"}))
    assert client.get(BASE).status_code == 403
    assert client.post(f"{BASE}/database/test").status_code == 200
    as_user(make_ctx(permissions=set()))
    assert client.get(f"{BASE}/database").status_code == 403


def test_unauthenticated(client):
    assert client.get(BASE).status_code == 401
    assert client.post(f"{BASE}/database/test").status_code == 401


def test_ollama_connected_and_empty():
    def ok(models):
        return httpx.MockTransport(lambda req: httpx.Response(200, json={"models": models}))

    probes.set_transport(ok([{"name": "x"}]))
    assert probes.probe_ollama().status == S.connected
    probes.set_transport(ok([]))
    assert probes.probe_ollama().status == S.degraded
    probes.set_transport(httpx.MockTransport(lambda req: httpx.Response(500)))
    assert probes.probe_ollama().status == S.error


def test_redis_probe_states(monkeypatch):
    assert probes.probe_redis(None).status == S.not_configured
    assert probes.probe_redis("http://x").status == S.error
    assert probes.probe_redis("redis://127.0.0.1:1").status == S.unavailable


def test_docker_gpu_probes(monkeypatch):
    monkeypatch.setattr(probes.shutil, "which", lambda _n: None)
    monkeypatch.setattr(probes, "DOCKER_SOCKETS", ("/nonexistent/docker.sock",))
    assert probes.probe_docker().status == S.unavailable
    assert probes.probe_gpu().status == S.unavailable
    monkeypatch.setattr(probes.shutil, "which", lambda _n: "/bin/docker")
    assert probes.probe_docker().status == S.degraded


def test_probe_crash_reported_as_error(db, owner_ctx, settings, monkeypatch):
    def boom(*_a):
        raise RuntimeError("x")

    spec = service.Spec("database", "d", "storage", (), boom)
    r, _ = service._run(spec, db, owner_ctx, settings)
    assert r.status == S.error and "RuntimeError" in r.detail


def test_llm_providers_status_from_gateway(authed_client):
    c = authed_client
    pr = c.get("/api/v1/providers")
    if pr.status_code != 200:
        pytest.skip("gateway_providers routes unavailable")
    by = {i["key"]: i for i in c.get(BASE).json()}
    # default tenant only has the simulated fallback: must not claim a real provider
    assert by["llm_providers"]["status"] == "not_configured"
    assert "fallback" in by["llm_providers"]["detail"].lower()


def test_aggregate():
    from aurora.contracts.gateway import ProviderKind, ProviderOut, ProviderStatus

    def p(st, flavor=None):
        return ProviderOut(id=uuid.uuid4(), name="n", kind=ProviderKind.openai_compatible, base_url=None,
                           has_api_key=False, default_model=None, enabled=True, status=st, simulated=False,
                           config={"flavor": flavor} if flavor else {})

    assert service._aggregate([]).status == S.not_configured
    assert service._aggregate([p(ProviderStatus.healthy)]).status == S.connected
    assert service._aggregate([p(ProviderStatus.healthy), p(ProviderStatus.down)]).status == S.degraded
    assert service._aggregate([p(ProviderStatus.down)]).status == S.error
    assert service._aggregate([p(ProviderStatus.unconfigured)]).status == S.not_configured


def test_overview_counts(db, owner_ctx, settings):
    o = service.overview(db, owner_ctx, settings)
    assert set(o) == {"connected", "not_configured", "unavailable", "degraded_or_error"}
    assert o["connected"] >= 1 and sum(o.values()) <= len(KEYS)


def test_overview_contributor_registered(app):
    from aurora.registry import overview_contributors
    assert "integrations" in overview_contributors()
