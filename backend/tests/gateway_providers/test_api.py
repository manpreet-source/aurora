from __future__ import annotations

import json

import httpx
import pytest
from aurora.contracts.gateway import LOCAL_FALLBACK_LABEL
from aurora.errors import Unavailable
from aurora.gateway_providers import service, vault
from aurora.gateway_providers.adapters import LocalFallbackAdapter, OpenAICompatibleAdapter, set_transport
from aurora.gateway_providers.models import ProviderRow
from sqlalchemy import select

P = "/api/v1/providers"
SECRET = "sk-live-VERYSECRET-999"


def create(c, **kw):  # noqa: ANN001, ANN201
    body = {"name": "vllm", "kind": "openai_compatible", "base_url": "http://127.0.0.1:8000/v1",
            "api_key": SECRET, **kw}
    return c.post(P, json=body)


def test_module_loaded(app) -> None:  # noqa: ANN001
    st = {m.name: m.status for m in app.state.module_status}
    assert st["gateway_providers"] == "loaded"


def test_list_seeds_fallback_once(authed_client) -> None:  # noqa: ANN001
    for _ in range(2):
        r = authed_client.get(P)
        assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    fb = items[0]
    assert fb["kind"] == "local_fallback" and fb["simulated"] is True and fb["status"] == "healthy"
    assert LOCAL_FALLBACK_LABEL in fb["status_detail"] and fb["has_api_key"] is False


def test_create_never_returns_or_stores_plaintext_key(authed_client, db) -> None:  # noqa: ANN001
    r = create(authed_client)
    assert r.status_code == 201, r.text
    assert SECRET not in r.text and r.json()["has_api_key"] is True and r.json()["status"] == "unconfigured"
    assert SECRET not in authed_client.get(P).text
    assert SECRET not in authed_client.get(f"{P}/{r.json()['id']}").text
    row = db.execute(select(ProviderRow).where(ProviderRow.name == "vllm")).scalar_one()
    assert SECRET not in row.api_key_encrypted and vault.decrypt_secret(row.api_key_encrypted) == SECRET


def test_create_validation(authed_client) -> None:  # noqa: ANN001
    assert authed_client.post(P, json={"name": "x", "kind": "openai_compatible"}).status_code == 400
    assert create(authed_client, base_url="ftp://x").status_code == 400
    assert create(authed_client, base_url="http://169.254.169.254/latest").status_code == 400
    assert create(authed_client, base_url="http://u:p@127.0.0.1/v1").status_code == 400
    assert create(authed_client, base_url="http://[fe80::1]/v1").status_code == 400
    assert create(authed_client, config={"api_key": "x"}).status_code == 400
    assert create(authed_client, config={"bogus": 1}).status_code == 400
    assert authed_client.post(P, json={"name": "x", "kind": "anthropic", "evil": 1}).status_code == 422
    assert authed_client.post(P, json={"name": "fb", "kind": "local_fallback"}).status_code == 409
    assert create(authed_client, base_url="http://localhost:11434/v1", name="ollama").status_code == 201
    assert create(authed_client, base_url="http://192.168.1.20:8000/v1", name="lan").status_code == 201
    assert create(authed_client, name="ollama").status_code == 409  # duplicate name


def test_idempotency_key(authed_client) -> None:  # noqa: ANN001
    h = {"Idempotency-Key": "k1"}
    body = {"name": "a", "kind": "anthropic", "api_key": SECRET}
    r1 = authed_client.post(P, json=body, headers=h)
    r2 = authed_client.post(P, json=body, headers=h)
    assert r1.status_code == 201 and r2.status_code == 201 and r2.headers["Idempotent-Replayed"] == "true"
    assert r1.json()["id"] == r2.json()["id"]
    r3 = authed_client.post(P, json={**body, "name": "b"}, headers=h)
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_key_reuse"


def test_update_and_key_semantics(authed_client, db) -> None:  # noqa: ANN001
    pid = create(authed_client).json()["id"]
    r = authed_client.patch(f"{P}/{pid}", json={"enabled": False, "default_model": "qwen", "api_key": ""})
    assert r.status_code == 200
    j = r.json()
    assert j["enabled"] is False and j["default_model"] == "qwen" and j["has_api_key"] is False
    assert authed_client.patch(f"{P}/{pid}", json={"base_url": "http://169.254.1.1"}).status_code == 400
    assert authed_client.patch(f"{P}/{pid}", json={"tenant_id": "x"}).status_code == 422
    assert authed_client.patch(f"{P}/00000000-0000-4000-8000-000000000000", json={}).status_code == 404


def test_fallback_protected(authed_client) -> None:  # noqa: ANN001
    fid = authed_client.get(P).json()[0]["id"]
    assert authed_client.delete(f"{P}/{fid}").status_code == 409
    assert authed_client.patch(f"{P}/{fid}", json={"base_url": "http://x"}).status_code == 400
    assert authed_client.patch(f"{P}/{fid}", json={"enabled": False}).json()["enabled"] is False


def test_delete(authed_client) -> None:  # noqa: ANN001
    pid = create(authed_client).json()["id"]
    assert authed_client.delete(f"{P}/{pid}").status_code == 204
    assert authed_client.get(f"{P}/{pid}").status_code == 404


def test_live_test_endpoint_updates_status(authed_client) -> None:  # noqa: ANN001
    state = {"up": True}

    def h(r: httpx.Request) -> httpx.Response:
        if not state["up"]:
            raise httpx.ConnectError("refused")
        assert r.headers["authorization"] == f"Bearer {SECRET}"
        return httpx.Response(200, json={"data": [{"id": "a"}, {"id": "b"}]})

    set_transport(httpx.MockTransport(h))
    pid = create(authed_client).json()["id"]
    r = authed_client.post(f"{P}/{pid}/test")
    assert r.status_code == 200
    assert r.json()["ok"] is True and r.json()["status"] == "healthy" and r.json()["models_found"] == 2
    assert r.json()["latency_ms"] is not None
    assert authed_client.get(f"{P}/{pid}").json()["last_checked_at"] is not None
    state["up"] = False
    r = authed_client.post(f"{P}/{pid}/test")
    assert r.json()["ok"] is False and r.json()["status"] == "down"
    assert authed_client.get(f"{P}/{pid}").json()["status"] == "down"
    fid = authed_client.get(P).json()[0]["id"]
    fr = authed_client.post(f"{P}/{fid}/test").json()
    assert fr["ok"] and fr["models_found"] == 1


# ---- authorization & isolation ----
def test_rbac(client, as_user, make_ctx) -> None:  # noqa: ANN001
    viewer = make_ctx(["viewer"])
    as_user(viewer)
    assert viewer.can("providers:read") is False or client.get(P).status_code == 200
    as_user(make_ctx(permissions={"providers:read"}))
    assert client.get(P).status_code == 200
    assert create(client).status_code == 403
    assert client.post(f"{P}/{client.get(P).json()[0]['id']}/test").status_code == 403
    as_user(make_ctx(permissions=set()))
    assert client.get(P).status_code == 403
    as_user(make_ctx(permissions={"providers:manage"}))
    assert create(client).status_code == 201
    assert client.get(P).status_code == 403  # manage does not imply read


def test_unauthenticated(client) -> None:  # noqa: ANN001
    assert client.get(P).status_code == 401


def test_tenant_isolation(client, as_user, make_ctx, tenant_a, tenant_b) -> None:  # noqa: ANN001
    as_user(make_ctx(["owner"], tenant_id=tenant_a))
    pid = create(client).json()["id"]
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    items = client.get(P).json()
    assert [i["kind"] for i in items] == ["local_fallback"]
    assert client.get(f"{P}/{pid}").status_code == 404
    assert client.patch(f"{P}/{pid}", json={"enabled": False}).status_code == 404
    assert client.delete(f"{P}/{pid}").status_code == 404
    assert client.post(f"{P}/{pid}/test").status_code == 404
    assert create(client).status_code == 201  # same name allowed in another tenant


# ---- service-level API used by gateway_routing ----
def test_get_adapter_and_list_enabled(authed_client, db, tenant_a, tenant_b) -> None:  # noqa: ANN001
    pid = create(authed_client).json()["id"]
    import uuid
    uid = uuid.UUID(pid)
    ad = service.get_adapter(db, uid, tenant_id=tenant_a)
    assert isinstance(ad, OpenAICompatibleAdapter) and ad._key == SECRET
    with pytest.raises(Exception, match="not found"):
        service.get_adapter(db, uid, tenant_id=tenant_b)
    enabled = service.list_enabled(db, tenant_a)
    assert {p.kind.value for p in enabled} == {"local_fallback", "openai_compatible"}
    authed_client.patch(f"{P}/{pid}", json={"enabled": False})
    assert {p.kind.value for p in service.list_enabled(db, tenant_a)} == {"local_fallback"}
    with pytest.raises(Unavailable):
        service.get_adapter(db, uid, tenant_id=tenant_a)
    fid = next(p.id for p in service.list_enabled(db, tenant_a))
    assert isinstance(service.get_adapter(db, fid, tenant_id=tenant_a), LocalFallbackAdapter)


def test_ensure_defaults_idempotent_per_tenant(db, tenant_a, tenant_b) -> None:  # noqa: ANN001
    for t in (tenant_a, tenant_a, tenant_b):
        service.ensure_defaults(db, t)
    db.commit()
    rows = db.execute(select(ProviderRow)).scalars().all()
    assert sorted(str(r.tenant_id) for r in rows) == sorted([str(tenant_a), str(tenant_b)])


def test_mutations_are_audited_without_secrets(authed_client, db) -> None:  # noqa: ANN001
    pid = create(authed_client).json()["id"]
    authed_client.patch(f"{P}/{pid}", json={"api_key": "another-secret-value"})
    authed_client.delete(f"{P}/{pid}")
    from aurora.audit.models import AuditEvent  # type: ignore[import-not-found]
    evs = db.execute(select(AuditEvent)).scalars().all()
    actions = [e.action for e in evs if e.action.startswith("provider.")]
    assert actions == ["provider.create", "provider.update", "provider.delete"]
    blob = json.dumps([e.details for e in evs])
    assert SECRET not in blob and "another-secret-value" not in blob


def test_vault_key_derivation_and_url_rules() -> None:
    tok = vault.encrypt_secret("abc")
    assert tok != "abc" and vault.decrypt_secret(tok) == "abc"
    assert vault.validate_base_url("http://127.0.0.1:11434/v1/") == "http://127.0.0.1:11434/v1"
    for bad in ("file:///etc/passwd", "http://metadata.google.internal/", "http://169.254.169.254", "//x", ""):
        with pytest.raises(Exception):  # noqa: B017, PT011
            vault.validate_base_url(bad)
