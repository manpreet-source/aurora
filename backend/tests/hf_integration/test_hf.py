from __future__ import annotations

import json

import httpx
import pytest
from aurora.errors import ValidationFailed
from aurora.hf_integration import hub, service
from aurora.hf_integration.adapter import validate_endpoint_url

API = "/api/v1/hf"
REQS: list[httpx.Request] = []

MODELS = {
    "acme/open-model": {"id": "acme/open-model", "pipeline_tag": "text-generation", "downloads": 10, "likes": 2,
                        "tags": ["license:apache-2.0"], "cardData": {"license": "apache-2.0"},
                        "lastModified": "2025-01-02T03:04:05.000Z", "usedStorage": 5000,
                        "siblings": [{"rfilename": "config.json", "size": 100},
                                     {"rfilename": "model.safetensors", "size": 4900}]},
    "acme/nc-gated": {"id": "acme/nc-gated", "gated": "manual", "tags": ["license:cc-by-nc-4.0"],
                      "siblings": [{"rfilename": "a.bin"}]},
    "acme/nolicence": {"id": "acme/nolicence", "tags": []},
}


def handler(request: httpx.Request) -> httpx.Response:
    REQS.append(request)
    p = request.url.path
    if request.url.host.endswith("huggingface.cloud"):
        if p.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        return httpx.Response(404, json={})
    if p == "/api/models":
        q = request.url.params.get("search", "")
        return httpx.Response(200, json=[m for k, m in MODELS.items() if q in k])
    name = p.removeprefix("/api/models/").split("/revision/")[0]
    if name == "acme/boom":
        return httpx.Response(500)
    if name in MODELS:
        return httpx.Response(200, json=MODELS[name])
    return httpx.Response(404, json={"error": "nf"})


@pytest.fixture(autouse=True)
def stub():
    REQS.clear()
    t = httpx.MockTransport(handler)
    hub.set_transport(t)
    service.set_endpoint_transport(t)
    yield
    hub.set_transport(None)
    service.set_endpoint_transport(None)


def test_wiring(authed_client) -> None:  # noqa: ANN001
    assert authed_client.get(f"{API}/status").status_code == 200


def test_status_honest(authed_client) -> None:  # noqa: ANN001
    j = authed_client.get(f"{API}/status").json()
    assert j["availability"] == "unverified" and j["live_verified"] is False and j["token_configured"] is False
    assert "stub" in j["detail"]


def test_search_and_warnings(authed_client) -> None:  # noqa: ANN001
    r = authed_client.get(f"{API}/models/search", params={"q": "acme", "limit": 5})
    assert r.status_code == 200
    by = {m["repo_id"]: m for m in r.json()}
    assert by["acme/open-model"]["license"] == "apache-2.0" and by["acme/open-model"]["licence_warnings"] == []
    assert by["acme/open-model"]["source_url"].endswith("/acme/open-model")
    w = " ".join(by["acme/nc-gated"]["licence_warnings"])
    assert "non-commercial" in w and "gated" in w
    assert "missing" in by["acme/nolicence"]["licence_warnings"][0]
    assert REQS[0].headers.get("authorization") is None  # token optional


def test_detail(authed_client) -> None:  # noqa: ANN001
    j = authed_client.get(f"{API}/models/detail", params={"repo_id": "acme/open-model"}).json()
    assert j["size_bytes"] == 5000 and j["pipeline_tag"] == "text-generation"
    assert authed_client.get(f"{API}/models/detail", params={"repo_id": "acme/none"}).status_code == 404
    assert authed_client.get(f"{API}/models/detail", params={"repo_id": "acme/boom"}).status_code == 503
    assert authed_client.get(f"{API}/models/detail", params={"repo_id": "bad id"}).status_code == 422


def test_plan_no_download(authed_client) -> None:  # noqa: ANN001
    r = authed_client.post(f"{API}/download-plans", json={"repo_id": "acme/open-model", "purpose": "eval"})
    assert r.status_code == 201
    j = r.json()
    assert j["status"] == "planned" and j["estimated_size_bytes"] == 5000
    assert j["files"] == ["config.json", "model.safetensors"]
    # only metadata endpoints were hit; never a /resolve/ file URL
    assert all("/resolve/" not in str(q.url) for q in REQS)
    lst = authed_client.get(f"{API}/download-plans").json()
    assert [p["id"] for p in lst["items"]] == [j["id"]]
    nc = authed_client.post(f"{API}/download-plans", json={"repo_id": "acme/nc-gated"}).json()
    assert nc["licence_warnings"]


def test_plan_unavailable_not_faked(authed_client) -> None:  # noqa: ANN001
    assert authed_client.post(f"{API}/download-plans", json={"repo_id": "acme/boom"}).status_code == 503
    assert authed_client.get(f"{API}/download-plans").json()["items"] == []


def test_plan_audited_and_tenant_isolated(authed_client, db, tenant_a, tenant_b, as_user, make_ctx) -> None:  # noqa: ANN001
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select
    authed_client.post(f"{API}/download-plans", json={"repo_id": "acme/open-model"})
    db.info["tenant_id"] = tenant_a
    acts = db.execute(select(AuditEvent.action).where(AuditEvent.tenant_id == tenant_a)).scalars().all()
    assert "hf.download_plan.create" in acts
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{API}/download-plans").json()["items"] == []


def test_rbac(client, as_user, make_ctx) -> None:  # noqa: ANN001
    as_user(make_ctx(["viewer"]))
    assert client.post(f"{API}/download-plans", json={"repo_id": "acme/open-model"}).status_code == 403
    assert client.post(f"{API}/endpoints/check", json={"base_url": "https://x.endpoints.huggingface.cloud",
                                                       "model": "m"}).status_code == 403
    as_user(None)
    assert client.get(f"{API}/status").status_code in (401, 403)


def test_endpoint_check(authed_client) -> None:  # noqa: ANN001
    ok = authed_client.post(f"{API}/endpoints/check",
                            json={"base_url": "https://abc.endpoints.huggingface.cloud/v1", "model": "m"}).json()
    assert ok["availability"] == "available" and ok["latency_ms"] is not None
    for bad in ("http://abc.endpoints.huggingface.cloud", "https://evil.example.com", "https://169.254.169.254/",
                "https://huggingface.co.evil.com"):
        assert authed_client.post(f"{API}/endpoints/check", json={"base_url": bad, "model": "m"}).status_code == 422


def test_endpoint_down(authed_client) -> None:  # noqa: ANN001
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("x")
    service.set_endpoint_transport(httpx.MockTransport(boom))
    j = authed_client.post(f"{API}/endpoints/check",
                           json={"base_url": "https://abc.endpoints.huggingface.cloud", "model": "m"}).json()
    assert j["availability"] == "unavailable"


def test_validate_endpoint() -> None:
    assert validate_endpoint_url("https://a.hf.space/") == "https://a.hf.space"
    with pytest.raises(ValidationFailed):
        validate_endpoint_url("https://u:p@a.hf.space")


def test_warning_rules() -> None:
    assert hub.licence_warnings("mit", False) == []
    assert any("non-commercial" in w for w in hub.licence_warnings("cc-by-nc-4.0", False))
    assert any("custom" in w for w in hub.licence_warnings("llama3", False))
    assert any("gated" in w for w in hub.licence_warnings("mit", True))


def test_token_sent_never_returned(settings, app, authed_client) -> None:  # noqa: ANN001
    from pydantic import SecretStr
    app.state.settings.hf_token = SecretStr("hf_secrettoken123")
    j = authed_client.get(f"{API}/status").json()
    assert j["token_configured"] is True and "hf_secrettoken123" not in json.dumps(j)
    authed_client.get(f"{API}/models/search")
    assert REQS[-1].headers["authorization"] == "Bearer hf_secrettoken123"
