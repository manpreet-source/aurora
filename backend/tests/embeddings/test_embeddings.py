from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from aurora import registry
from aurora.contracts.common import AuthContext
from aurora.contracts.memory import MemoryCreate, SourceRef
from aurora.contracts.taskkinds import discover_task_kinds
from aurora.embeddings import providers, service
from aurora.embeddings.models import EmbeddingsVector
from aurora.errors import Unavailable
from aurora.gateway_providers import vault
from aurora.gateway_providers.models import ProviderRow
from aurora.memory import service as memory_service
from sqlalchemy import select

API = "/api/v1/embeddings"


class Stub:
    """Local OpenAI-compatible /embeddings server (3-dim vectors derived from text length). Not a real model."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.mode = "ok"
        stub = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                stub.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                if stub.mode == "500":
                    self.send_response(500)
                    self.end_headers()
                    return
                inputs = body["input"]
                data = [{"index": i, "embedding": [float(len(t)), 1.0, 0.5]} for i, t in enumerate(inputs)]
                if stub.mode == "short":
                    data = data[:-1]
                if stub.mode == "reversed":
                    data = list(reversed(data))
                raw = json.dumps({"data": data}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *a: Any) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub() -> Iterator[Stub]:
    s = Stub()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def no_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "_gate", lambda *a, **k: None)
    monkeypatch.setattr(memory_service, "_gate", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def wired_kind() -> Iterator[None]:
    """Stand-in for task_wiring (not built yet): register our spec the way it will, via the tasks kind registry."""
    from aurora.tasks import kinds

    spec = discover_task_kinds(("embeddings",))[0]
    kinds.register_task_kind(kinds.TaskKind(spec.kind, spec.handler, spec.description, spec.input_schema,
                                            spec.risk_level, spec.maturity, spec.input_model))
    yield
    kinds.unregister_task_kind(spec.kind)


@pytest.fixture
def tdb(db, tenant_a: uuid.UUID):  # noqa: ANN001, ANN201
    db.info["tenant_id"] = tenant_a
    return db


def add_gateway(db, tenant: uuid.UUID, url: str, *, model: str | None = "embed-x", name: str = "stubgw") -> None:  # noqa: ANN001
    db.add(ProviderRow(tenant_id=tenant, name=name, kind="openai_compatible", base_url=url,
                       api_key_encrypted=vault.encrypt_secret("sk-test-123"), default_model=model, enabled=True,
                       status="healthy", status_detail="", config={}))
    db.commit()


def test_module_wiring(app) -> None:  # noqa: ANN001
    assert {m.name: m.status for m in app.state.module_status}["embeddings"] == "loaded"
    assert registry.get_service("embeddings") is not None
    assert "embeddings.reembed" in {k.kind for k in discover_task_kinds(("embeddings",))}


def test_providers_labelled_honestly(authed_client, tdb, stub, tenant_a) -> None:  # noqa: ANN001
    add_gateway(tdb, tenant_a, stub.url)
    r = authed_client.get(f"{API}/providers")
    assert r.status_code == 200
    by = {p["name"]: p for p in r.json()}
    assert by["local-hash"]["neural"] is False and by["local-hash"]["availability"] == "available"
    assert "not a neural" in by["local-hash"]["detail"]
    assert by["sentence-transformers"]["availability"] == "unavailable"
    gw = by["gateway:stubgw"]
    assert gw["neural"] is True and gw["availability"] == "unverified" and gw["model"] == "embed-x"


def test_embed_local_deterministic(authed_client) -> None:  # noqa: ANN001
    body = {"texts": ["alpha beta", "alpha beta", "gamma"], "include_vectors": True}
    j = authed_client.post(f"{API}/embed", json=body).json()
    assert (j["provider"], j["dim"], j["neural"], j["count"]) == ("local-hash", 256, False, 3)
    assert j["vectors"][0] == j["vectors"][1] != j["vectors"][2]
    assert authed_client.post(f"{API}/embed", json={"texts": ["x y"]}).json()["vectors"] is None


def test_embed_validation(authed_client) -> None:  # noqa: ANN001
    assert authed_client.post(f"{API}/embed", json={"texts": []}).status_code == 422
    assert authed_client.post(f"{API}/embed", json={"texts": ["  "]}).status_code == 422
    assert authed_client.post(f"{API}/embed", json={"texts": ["a"], "provider": "nope"}).status_code == 400
    r = authed_client.post(f"{API}/embed", json={"texts": ["a"], "provider": "sentence-transformers"})
    assert r.status_code == 503


def test_embed_via_gateway_stub(authed_client, tdb, stub, tenant_a) -> None:  # noqa: ANN001
    add_gateway(tdb, tenant_a, stub.url)
    r = authed_client.post(f"{API}/embed", json={"texts": ["abc", "de"], "provider": "gateway:stubgw",
                                                  "include_vectors": True})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["neural"] is True and j["dim"] == 3 and j["vectors"] == [[3.0, 1.0, 0.5], [2.0, 1.0, 0.5]]
    req = stub.requests[0]
    assert req["path"] == "/v1/embeddings" and req["auth"] == "Bearer sk-test-123"
    assert req["body"] == {"model": "embed-x", "input": ["abc", "de"]}
    stub.mode = "reversed"  # index ordering is honoured
    j = authed_client.post(f"{API}/embed", json={"texts": ["abc", "de"], "provider": "gateway:stubgw",
                                                 "include_vectors": True}).json()
    assert j["vectors"][0][0] == 3.0


def test_gateway_failures_are_errors_not_fakes(authed_client, tdb, stub, tenant_a) -> None:  # noqa: ANN001
    add_gateway(tdb, tenant_a, stub.url)
    body = {"texts": ["abc"], "provider": "gateway:stubgw"}
    stub.mode = "500"
    assert authed_client.post(f"{API}/embed", json=body).status_code == 502
    stub.mode = "short"
    assert authed_client.post(f"{API}/embed", json={**body, "texts": ["a", "b"]}).status_code == 502
    stub.close()
    assert authed_client.post(f"{API}/embed", json=body).status_code == 503


def test_gateway_without_model_is_not_configured(authed_client, tdb, stub, tenant_a) -> None:  # noqa: ANN001
    add_gateway(tdb, tenant_a, stub.url, model=None)
    by = {p["name"]: p for p in authed_client.get(f"{API}/providers").json()}
    assert by["gateway:stubgw"]["availability"] == "not_configured"
    assert authed_client.post(f"{API}/embed", json={"texts": ["a"], "provider": "gateway:stubgw"}).status_code == 503


def test_gateway_provider_is_tenant_isolated(authed_client, session_factory, stub, tenant_b) -> None:  # noqa: ANN001
    other = session_factory()
    other.info["tenant_id"] = tenant_b
    add_gateway(other, tenant_b, stub.url)
    other.close()
    assert "gateway:stubgw" not in {p["name"] for p in authed_client.get(f"{API}/providers").json()}


def test_rerank_lexical_labelled(authed_client) -> None:  # noqa: ANN001
    cands = ["the cat sat on the mat", "quantum chromodynamics lecture", "a black cat and a dog", ""]
    r = authed_client.post(f"{API}/rerank", json={"query": "black cat", "candidates": cands, "top_k": 2})
    j = r.json()
    assert r.status_code == 200 and j["reranker"] == "lexical-cross-v1" and j["neural"] is False
    assert [i["index"] for i in j["items"]] == [2, 0]
    assert j["items"][0]["text"] == cands[2] and j["items"][0]["score"] > j["items"][1]["score"]
    bad = authed_client.post(f"{API}/rerank", json={"query": "q", "candidates": ["a"], "reranker": "zzz"})
    assert bad.status_code == 400
    ce = authed_client.post(f"{API}/rerank", json={"query": "q", "candidates": ["a"], "reranker": "st-cross-encoder"})
    assert ce.status_code == 503


def test_reranker_plugin(authed_client) -> None:  # noqa: ANN001
    class Rev:
        name, neural = "rev", False

        def rerank(self, query: str, candidates: list[str]) -> list[float]:
            return [float(i) for i in range(len(candidates))]

    registry.register_plugin("reranker", "rev", Rev())
    try:
        j = authed_client.post(f"{API}/rerank", json={"query": "q", "candidates": ["a", "b"], "reranker": "rev"}).json()
        assert [i["index"] for i in j["items"]] == [1, 0]
    finally:
        registry.unregister_plugin("reranker", "rev")


def test_store_stats_stale(authed_client, tdb, stub, tenant_a, owner_ctx) -> None:  # noqa: ANN001
    add_gateway(tdb, tenant_a, stub.url)
    service.store_vectors(tdb, owner_ctx, "memory", [("m1", "hello world"), ("m2", "second")], provider="local-hash")
    service.store_vectors(tdb, owner_ctx, "documents", [("d1", "doc text")], provider="gateway:stubgw")
    tdb.commit()
    j = authed_client.get(f"{API}/stats").json()
    assert j["total"] == 3 and j["stale"] == 1  # default is local-hash; the gateway vector differs
    rows = {(r["owner_module"], r["provider"]): r for r in j["rows"]}
    assert rows[("memory", "local-hash")]["dim"] == 256 and rows[("memory", "local-hash")]["count"] == 2
    assert rows[("documents", "gateway:stubgw")]["dim"] == 3 and rows[("documents", "gateway:stubgw")]["version"] == "1"
    # upsert keeps one row per owner
    service.store_vectors(tdb, owner_ctx, "memory", [("m1", "changed")], provider="local-hash")
    tdb.commit()
    assert authed_client.get(f"{API}/stats").json()["total"] == 3
    # provider is known to have produced vectors -> now "available"
    by = {p["name"]: p for p in authed_client.get(f"{API}/providers").json()}
    assert by["gateway:stubgw"]["availability"] == "available"


def test_stats_tenant_isolation(authed_client, session_factory, make_ctx, tenant_b) -> None:  # noqa: ANN001
    other = make_ctx(["owner"], tenant_id=tenant_b)
    s = session_factory()
    s.info["tenant_id"] = tenant_b
    service.store_vectors(s, other, "memory", [("x", "secret")], provider="local-hash")
    s.commit()
    s.close()
    assert authed_client.get(f"{API}/stats").json()["total"] == 0


def test_store_rejects_bad_owner(tdb, owner_ctx) -> None:  # noqa: ANN001
    from aurora.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        service.store_vectors(tdb, owner_ctx, "other", [("a", "b")])


def seed_memory(db, ctx: AuthContext, n: int) -> list[str]:  # noqa: ANN001
    ids = []
    for i in range(n):
        out = memory_service.create_record(db, ctx, MemoryCreate(content=f"note number {i} about topic {i}",
                                                                 source=SourceRef(type="user")))
        ids.append(str(out.id))
    db.commit()
    return ids


def test_reembed_memory_skips_current_and_updates_stale(tdb, stub, tenant_a, owner_ctx) -> None:  # noqa: ANN001
    add_gateway(tdb, tenant_a, stub.url)
    ids = seed_memory(tdb, owner_ctx, 5)
    params = {"target_provider": "local-hash", "owner_module": "memory", "only_stale": True, "batch_size": 2}
    r1 = service.run_reembed(tdb, owner_ctx, params, check=lambda: None)
    assert (r1["total"], r1["processed"], r1["skipped"], r1["neural"]) == (5, 5, 0, False)
    r2 = service.run_reembed(tdb, owner_ctx, params, check=lambda: None)
    assert (r2["processed"], r2["skipped"]) == (0, 5)
    r3 = service.run_reembed(tdb, owner_ctx, {**params, "target_provider": "gateway:stubgw", "batch_size": 3},
                             check=lambda: None)
    assert (r3["processed"], r3["dim"], r3["neural"]) == (5, 3, True)
    rows = tdb.execute(select(EmbeddingsVector)).scalars().all()
    assert {r.owner_id for r in rows} == set(ids) and {r.provider for r in rows} == {"gateway:stubgw"}
    assert len(stub.requests) == 2  # 5 texts in batches of 3
    r4 = service.run_reembed(tdb, owner_ctx, {**params, "only_stale": False}, check=lambda: None)
    assert r4["processed"] == 5


def test_reembed_cancellation(tdb, owner_ctx) -> None:  # noqa: ANN001
    seed_memory(tdb, owner_ctx, 3)

    def boom() -> None:
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError):
        service.run_reembed(tdb, owner_ctx, {"target_provider": "local-hash"}, check=boom)


def test_reembed_documents_needs_registered_source(tdb, owner_ctx) -> None:  # noqa: ANN001
    prior = registry.get_plugin("embedding_source", "documents")  # the documents module registers one when loaded
    if prior is not None:
        registry.unregister_plugin("embedding_source", "documents")
    try:
        _reembed_documents_source_checks(tdb, owner_ctx)
    finally:
        if prior is not None:
            registry.register_plugin("embedding_source", "documents", prior)


def _reembed_documents_source_checks(tdb, owner_ctx) -> None:  # noqa: ANN001
    with pytest.raises(Unavailable):
        service.run_reembed(tdb, owner_ctx, {"target_provider": "local-hash", "owner_module": "documents"},
                            check=lambda: None)
    registry.register_plugin("embedding_source", "documents", lambda db, ctx: iter([("d1", "doc one")]))
    try:
        r = service.run_reembed(tdb, owner_ctx, {"target_provider": "local-hash", "owner_module": "documents"},
                                check=lambda: None)
        assert r["processed"] == 1
    finally:
        registry.unregister_plugin("embedding_source", "documents")


def test_reembed_route(authed_client, tdb, owner_ctx) -> None:  # noqa: ANN001
    seed_memory(tdb, owner_ctx, 2)
    r = authed_client.post(f"{API}/reembed", json={"target_provider": "local-hash"})
    assert r.status_code == 202, r.text
    assert r.json()["kind"] == "embeddings.reembed" and uuid.UUID(r.json()["task_id"])
    assert authed_client.post(f"{API}/reembed", json={"target_provider": "nope"}).status_code == 400
    assert authed_client.post(f"{API}/reembed", json={"target_provider": "sentence-transformers"}).status_code == 503
    assert authed_client.post(f"{API}/reembed", json={"target_provider": "local-hash", "batch_size": 0}).status_code == 422


def test_reembed_audited(authed_client, tdb, owner_ctx) -> None:  # noqa: ANN001
    from aurora.audit.models import AuditEvent

    authed_client.post(f"{API}/reembed", json={"target_provider": "local-hash"})
    tdb.rollback()
    acts = {a for (a,) in tdb.execute(select(AuditEvent.action)).all()}
    assert "embeddings.reembed.start" in acts


def test_rbac(authed_client, as_user, make_ctx) -> None:  # noqa: ANN001
    reader = make_ctx(permissions={"embeddings:read"})
    as_user(reader)
    assert authed_client.get(f"{API}/providers").status_code == 200
    assert authed_client.post(f"{API}/reembed", json={"target_provider": "local-hash"}).status_code == 403
    as_user(make_ctx(permissions={"memory:read"}))
    for path in ("providers", "stats", "pgvector-spec"):
        assert authed_client.get(f"{API}/{path}").status_code == 403
    assert authed_client.post(f"{API}/embed", json={"texts": ["a"]}).status_code == 403
    assert authed_client.post(f"{API}/rerank", json={"query": "a", "candidates": ["a"]}).status_code == 403


def test_pgvector_spec(authed_client) -> None:  # noqa: ANN001
    j = authed_client.get(f"{API}/pgvector-spec").json()
    assert j["column_type"] == "vector(256)" and j["applied"] is False
    assert "hnsw" in j["index_ddl"] and "vector_cosine_ops" in j["index_ddl"]


def test_local_hash_properties() -> None:
    p = providers.LocalHashProvider()
    a, b, c = p.embed(["running fast", "runing fast", "zebra quartz"])
    assert providers.cosine(a, b) > providers.cosine(a, c)
    assert abs(sum(x * x for x in a) - 1.0) < 1e-9
    assert p.embed(["running fast"])[0] == a


def test_reembed_commits_per_batch_before_progress(tdb, owner_ctx) -> None:  # noqa: ANN001
    seed_memory(tdb, owner_ctx, 5)
    events: list[str] = []
    service.run_reembed(tdb, owner_ctx, {"target_provider": "local-hash", "batch_size": 2}, check=lambda: None,
                        progress=lambda v, m: events.append("progress"), commit=lambda: (events.append("commit"),
                                                                                         tdb.commit()))
    assert events == ["commit", "progress"] * 3


def test_reembed_retries_transient_and_keeps_committed_batches(tdb, owner_ctx, monkeypatch) -> None:  # noqa: ANN001
    from aurora.errors import UpstreamError

    seed_memory(tdb, owner_ctx, 4)
    monkeypatch.setattr(service, "_sleep", lambda s: None)
    real = service.store_vectors
    calls = {"n": 0}

    def flaky(*a, **k):  # noqa: ANN002, ANN003, ANN202
        calls["n"] += 1
        if calls["n"] == 1:
            raise UpstreamError("boom")
        if calls["n"] >= 3:
            raise UpstreamError("down")
        return real(*a, **k)

    monkeypatch.setattr(service, "store_vectors", flaky)
    with pytest.raises(UpstreamError):
        service.run_reembed(tdb, owner_ctx, {"target_provider": "local-hash", "batch_size": 2},
                            check=lambda: None, commit=tdb.commit)
    assert tdb.execute(select(EmbeddingsVector)).scalars().all().__len__() == 2  # first batch survived retry+commit
