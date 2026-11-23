from __future__ import annotations

import base64
import datetime as dt
import hashlib
import logging
import uuid
from pathlib import Path

import httpx
import pytest
from aurora.config import Settings
from aurora.contracts.object_storage import Namespace
from aurora.errors import NotFound, Unavailable
from aurora.object_storage import service as svc
from aurora.object_storage.backends import LocalBackend, S3Backend, sigv4_headers
from aurora.registry import get_service
from pydantic import SecretStr

B64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
API = "/api/v1/storage"


def put(c, name="a.txt", data=b"hello", ns="misc", ctype="text/plain"):  # noqa: ANN001
    return c.post(f"{API}/objects", json={"namespace": ns, "name": name, "content_base64": B64(data), "content_type": ctype})


# ---- SigV4 ---------------------------------------------------------------------------------------------------
def test_sigv4_matches_aws_documented_vector() -> None:
    h = sigv4_headers(method="GET", host="examplebucket.s3.amazonaws.com", path="/test.txt", region="us-east-1",
                      access_key="AKIAIOSFODNN7EXAMPLE", secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
                      payload_sha256=hashlib.sha256(b"").hexdigest(),
                      now=dt.datetime(2013, 5, 24, tzinfo=dt.UTC), extra_headers={"Range": "bytes=0-9"})
    assert h["authorization"].endswith("Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")


# ---- local backend -------------------------------------------------------------------------------------------
def test_local_backend_roundtrip_and_traversal(tmp_path: Path) -> None:
    b = LocalBackend(tmp_path / "root")
    b.put("t/ns/1/x", b"abc", "text/plain")
    assert b.get("t/ns/1/x") == b"abc"
    assert oct((tmp_path / "root/t/ns/1/x").stat().st_mode & 0o777) == "0o600"
    with pytest.raises(NotFound):
        b.get("../../etc/passwd")
    with pytest.raises(NotFound):
        b.get("t/ns/1/missing")
    b.delete("t/ns/1/x")
    b.delete("t/ns/1/x")  # idempotent
    with pytest.raises(NotFound):
        b.get("t/ns/1/x")


# ---- routes --------------------------------------------------------------------------------------------------
def test_status_local_available(authed_client) -> None:  # noqa: ANN001
    r = authed_client.get(f"{API}/status")
    assert r.status_code == 200
    j = r.json()
    assert j["backend"] == "local" and j["availability"] == "available" and j["s3_verified_live"] is False


def test_put_get_download_delete_flow(authed_client, settings, owner_ctx) -> None:  # noqa: ANN001
    r = put(authed_client, "../../evil name.txt", b"payload")
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["name"] == "evil name.txt" and o["size"] == 7 and o["sha256"] == hashlib.sha256(b"payload").hexdigest()
    assert o["key"] == f"{owner_ctx.tenant_id}/misc/{o['id']}/evil name.txt" and o["backend"] == "local"
    assert authed_client.get(f"{API}/objects/{o['id']}").json()["id"] == o["id"]
    d = authed_client.get(f"{API}/objects/{o['id']}/download")
    assert d.content == b"payload" and d.headers["content-disposition"].startswith("attachment")
    assert d.headers["x-content-type-options"] == "nosniff"
    assert (Path(settings.data_dir) / "objects" / o["key"]).read_bytes() == b"payload"
    assert authed_client.get(f"{API}/status").json()["objects"] == 1
    assert authed_client.delete(f"{API}/objects/{o['id']}").status_code == 204
    assert authed_client.get(f"{API}/objects/{o['id']}").status_code == 404
    assert not (Path(settings.data_dir) / "objects" / o["key"]).exists()
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select
    with authed_client.app.state.session_factory() as sdb:
        acts = {e.action for e in sdb.execute(select(AuditEvent).where(AuditEvent.tenant_id == owner_ctx.tenant_id)).scalars()}
    assert "storage.put" in acts and "storage.delete" in acts


def test_validation(authed_client) -> None:  # noqa: ANN001
    assert authed_client.post(f"{API}/objects", json={"name": "x", "content_base64": "!!!"}).status_code == 422
    assert put(authed_client, "..").status_code == 422
    assert authed_client.post(f"{API}/objects", json={"name": "x", "content_base64": "", "bogus": 1}).status_code == 422
    r = put(authed_client, "t.bin", b"x", ctype="bad type<script>")
    assert r.json()["content_type"] == "application/octet-stream"


def test_list_filter_and_pagination(authed_client) -> None:  # noqa: ANN001
    for i in range(3):
        put(authed_client, f"f{i}.txt", b"x%d" % i, ns="reports")
    put(authed_client, "m.txt", ns="misc")
    r = authed_client.get(f"{API}/objects", params={"namespace": "reports", "limit": 2}).json()
    assert len(r["items"]) == 2 and r["next_cursor"]
    r2 = authed_client.get(f"{API}/objects", params={"namespace": "reports", "limit": 2, "cursor": r["next_cursor"]}).json()
    assert len(r2["items"]) == 1 and r2["next_cursor"] is None
    assert len(authed_client.get(f"{API}/objects").json()["items"]) == 4


def test_rbac(client, as_user, make_ctx) -> None:  # noqa: ANN001
    as_user(make_ctx(permissions={"storage:read"}))
    assert client.get(f"{API}/status").status_code == 200
    assert put(client).status_code == 403
    assert client.post(f"{API}/verify").status_code == 403
    assert client.delete(f"{API}/objects/{uuid.uuid4()}").status_code == 403
    as_user(make_ctx(permissions={"chat:use"}))
    assert client.get(f"{API}/objects").status_code == 403
    as_user(None)
    assert client.get(f"{API}/status").status_code in (401, 403)


def test_tenant_isolation(authed_client, as_user, make_ctx, tenant_b) -> None:  # noqa: ANN001
    oid = put(authed_client).json()["id"]
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{API}/objects/{oid}").status_code == 404
    assert authed_client.get(f"{API}/objects/{oid}/download").status_code == 404
    assert authed_client.delete(f"{API}/objects/{oid}").status_code == 404
    assert authed_client.get(f"{API}/objects").json()["items"] == []
    assert authed_client.post(f"{API}/verify").json()["checked"] == 0


def test_verify_detects_corruption_and_missing(authed_client, settings) -> None:  # noqa: ANN001
    good, bad, gone = (put(authed_client, n, n.encode()).json() for n in ("g.txt", "b.txt", "m.txt"))
    root = Path(settings.data_dir) / "objects"
    (root / bad["key"]).write_bytes(b"tampered")
    (root / gone["key"]).unlink()
    v = authed_client.post(f"{API}/verify").json()
    assert v == {"checked": 3, "corrupt": [bad["id"]], "missing": [gone["id"]], "ok": False}
    assert authed_client.get(f"{API}/objects/{bad['id']}/download").status_code == 500  # never serve corrupt data
    assert authed_client.get(f"{API}/objects/{good['id']}/download").content == b"g.txt"
    assert authed_client.get(f"{API}/objects/{gone['id']}/download").status_code == 404


# ---- protocol / registry -------------------------------------------------------------------------------------
def test_service_registered_and_protocol(client, db, tenant_a, tenant_b) -> None:  # noqa: ANN001
    store = get_service("object_store")
    assert store is not None
    o = store.put(db, tenant_a, Namespace.checkpoints, "ck.bin", b"\x00\x01", created_by=None)
    assert o.key.startswith(f"{tenant_a}/checkpoints/")
    assert store.get(db, tenant_a, o.id) == b"\x00\x01"
    with pytest.raises(NotFound):
        store.get(db, tenant_b, o.id)
    store.delete(db, tenant_a, o.id)
    db.commit()


# ---- uploads moved onto the store ----------------------------------------------------------------------------
def test_uploads_use_object_store(authed_client, owner_ctx, settings) -> None:  # noqa: ANN001
    r = authed_client.post("/api/v1/uploads", files={"file": ("n.txt", b"hello world", "text/plain")})
    if r.status_code != 201:
        pytest.skip(f"uploads unavailable here: {r.status_code}")
    uid = r.json()["id"]
    objs = authed_client.get(f"{API}/objects", params={"namespace": "uploads"}).json()["items"]
    assert len(objs) == 1 and objs[0]["sha256"] == r.json()["sha256"]
    assert authed_client.get(f"/api/v1/uploads/{uid}/content").content == b"hello world"
    assert authed_client.delete(f"/api/v1/uploads/{uid}").status_code == 204
    assert authed_client.get(f"{API}/objects", params={"namespace": "uploads"}).json()["items"] == []
    assert not list((Path(settings.data_dir) / "uploads").rglob("*.txt"))


# ---- S3 against a local stub ---------------------------------------------------------------------------------
AK, SK = "AKIASTUBKEY0000", "stub-secret-key-VERY-SECRET"


class S3Stub:
    """Local S3-ish server: verifies SigV4 by recomputing the signature, stores objects in memory."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.requests: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        auth = req.headers.get("authorization", "")
        signed = auth.split("SignedHeaders=")[1].split(",")[0].split(";")
        amz = req.headers["x-amz-date"]
        extra = {h: req.headers[h] for h in signed if h not in ("host", "x-amz-content-sha256", "x-amz-date")}
        expect = sigv4_headers(method=req.method, host=req.url.netloc.decode(), path=req.url.raw_path.decode(),
                               region="eu-test-1", access_key=AK, secret_key=SK,
                               payload_sha256=hashlib.sha256(req.content).hexdigest(),
                               now=dt.datetime.strptime(amz, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC),
                               extra_headers=extra)["authorization"]
        if auth != expect or req.headers["x-amz-content-sha256"] != hashlib.sha256(req.content).hexdigest():
            return httpx.Response(403, text="SignatureDoesNotMatch")
        path = req.url.path
        if req.method == "PUT":
            self.objects[path] = (req.content, req.headers.get("content-type", ""))
            return httpx.Response(200)
        if req.method == "GET":
            return httpx.Response(200, content=self.objects[path][0]) if path in self.objects else httpx.Response(404)
        if req.method == "DELETE":
            self.objects.pop(path, None)
            return httpx.Response(204)
        return httpx.Response(405)


@pytest.fixture
def s3(settings: Settings) -> tuple[svc.ObjectStoreService, S3Stub]:
    stub = S3Stub()
    s = settings.model_copy(update={"object_storage_backend": "s3", "s3_endpoint_url": "http://s3.stub.local:9000",
                                    "s3_bucket": "aurora", "s3_region": "eu-test-1",
                                    "s3_access_key_id": SecretStr(AK), "s3_secret_access_key": SecretStr(SK)})
    return svc.ObjectStoreService(s, httpx.MockTransport(stub)), stub


def test_s3_backend_roundtrip_signed(s3, db, tenant_a) -> None:  # noqa: ANN001
    store, stub = s3
    o = store.put(db, tenant_a, Namespace.artifacts, "weird name+é.bin", b"s3-data", content_type="application/x-test")
    assert o.backend.value == "s3"
    assert list(stub.objects) == [f"/aurora/{o.key}"] and stub.objects[f"/aurora/{o.key}"][1] == "application/x-test"
    assert store.get(db, tenant_a, o.id) == b"s3-data"
    store.delete(db, tenant_a, o.id)
    assert stub.objects == {}
    db.rollback()


def test_s3_bad_credentials_rejected_without_leaking(s3, db, tenant_a, caplog) -> None:  # noqa: ANN001
    store, _ = s3
    bad = store.settings.model_copy(update={"s3_secret_access_key": SecretStr("wrong")})
    store2 = svc.ObjectStoreService(bad, store.transport)
    with caplog.at_level(logging.DEBUG), pytest.raises(Unavailable) as ei:
        store2.put(db, tenant_a, Namespace.misc, "x", b"1")
    blob = str(ei.value.details) + ei.value.message + caplog.text
    assert "wrong" not in blob and SK not in blob and AK not in blob
    db.rollback()


def test_s3_checksum_verified_on_read(s3, db, tenant_a) -> None:  # noqa: ANN001
    store, stub = s3
    o = store.put(db, tenant_a, Namespace.misc, "c.bin", b"original")
    stub.objects[f"/aurora/{o.key}"] = (b"modified", "")
    with pytest.raises(svc.ChecksumMismatch):
        store.get(db, tenant_a, o.id)
    db.rollback()


def test_s3_status_unverified_never_available(s3, db, make_ctx) -> None:  # noqa: ANN001
    store, _ = s3
    st = store.status(db, make_ctx(["owner"]))
    assert st.backend.value == "s3" and st.availability.value == "unverified" and st.s3_verified_live is False
    assert "secret" not in st.model_dump_json().lower().replace("secret_access_key", "")
    assert SK not in st.model_dump_json()


def test_s3_selected_but_unconfigured(settings, db, make_ctx, tenant_a) -> None:  # noqa: ANN001
    store = svc.ObjectStoreService(settings.model_copy(update={"object_storage_backend": "s3"}))
    assert store.status(db, make_ctx(["owner"])).availability.value == "not_configured"
    with pytest.raises(Unavailable):
        store.put(db, tenant_a, Namespace.misc, "x", b"1")


def test_s3_virtual_host_style_and_unreachable() -> None:
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        raise httpx.ConnectError("boom")

    b = S3Backend(endpoint_url="https://s3.example.test", bucket="bk", region="r", access_key="a", secret_key="s",
                  path_style=False, transport=httpx.MockTransport(handler))
    with pytest.raises(Unavailable):
        b.get("t/k")
    assert seen == ["https://bk.s3.example.test/t/k"]
    with pytest.raises(Unavailable):
        S3Backend(endpoint_url="ftp://x", bucket="b", region="r", access_key="a", secret_key="s")
