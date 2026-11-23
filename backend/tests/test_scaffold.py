"""Scaffold self-tests: app boot, discovery, errors, ids, pagination, SSE, idempotency, tenant isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from aurora import clock, ids, pagination
from aurora.config import Settings
from aurora.contracts.common import AuthContext
from aurora.db import (
    Base,
    IdMixin,
    TenantMixin,
    TimestampMixin,
    make_engine,
    make_session_factory,
    session_scope,
)
from aurora.deps import get_tenant_db, require_permissions
from aurora.errors import Conflict, Forbidden, NotFound, ValidationFailed
from aurora.idempotency import IdempotencyGuard
from aurora.main import create_app
from aurora.modules import MODULES
from aurora.sse import parse_sse, sse_event
from fastapi import APIRouter, Depends, Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Mapped


class Note(Base, IdMixin, TenantMixin, TimestampMixin):
    __tablename__ = "scaffold_test_notes"
    text: Mapped[str]


def test_healthz_and_request_id(client: TestClient):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["x-request-id"]
    r2 = client.get("/healthz", headers={"X-Request-ID": "abc123"})
    assert r2.headers["x-request-id"] == "abc123"


def test_missing_modules_are_skipped_not_fatal(app):
    status = {m.name: m for m in app.state.module_status}
    assert set(status) == {m.name for m in MODULES}
    assert all(m.status in {"loaded", "skipped"} for m in status.values()), status


def test_all_contract_modules_are_loaded(app):
    bad = {m.name: m.status for m in app.state.module_status if m.status != "loaded"}
    assert not bad, bad
    assert len(app.state.module_status) == len(MODULES)


def test_error_envelope_404_and_validation(client: TestClient):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "not_found" and err["request_id"]


def test_app_errors_and_permissions(app, client, as_user, make_ctx):
    router = APIRouter()

    @router.get("/_t/boom")
    def boom():
        raise Conflict("nope", details={"x": 1})

    @router.get("/_t/secret")
    def secret(ctx: AuthContext = Depends(require_permissions("audit:read"))):
        return {"ok": True}

    @router.get("/_t/crash")
    def crash():
        raise RuntimeError("secret internals")

    app.include_router(router)
    r = client.get("/_t/boom")
    assert r.status_code == 409 and r.json()["error"] == {"code": "conflict", "message": "nope",
                                                          "details": {"x": 1}, "request_id": r.headers["x-request-id"]}
    from aurora import deps
    prev = deps._resolver
    deps.set_auth_resolver(None)
    try:
        assert client.get("/_t/secret").json()["error"]["code"] == "auth_unavailable"  # no resolver, no override
    finally:
        deps.set_auth_resolver(prev)
    as_user(make_ctx(["viewer"]))
    r = client.get("/_t/secret")
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    as_user(make_ctx(["admin"]))
    assert client.get("/_t/secret").status_code == 200
    r = client.get("/_t/crash")
    assert r.status_code == 500 and "secret internals" not in r.text


def test_prod_settings_reject_dev_secret():
    with pytest.raises(ValueError):
        Settings(_env_file=None, env="prod")


def test_ids_and_clock():
    assert isinstance(ids.new_id(), uuid.UUID)
    with pytest.raises(ValidationFailed):
        ids.parse_id("not-a-uuid")
    clock.set_clock(lambda: datetime(2030, 1, 1, tzinfo=UTC))
    try:
        assert clock.utcnow().year == 2030
    finally:
        clock.set_clock(None)
    assert clock.ensure_utc(datetime(2020, 1, 1)).tzinfo is not None


def test_tenant_isolation_and_stamping(db, tenant_a, tenant_b):
    Base.metadata.create_all(db.get_bind())
    db.add_all([Note(tenant_id=tenant_a, text="a1"), Note(tenant_id=tenant_b, text="b1")])
    db.commit()
    db.info["tenant_id"] = tenant_a
    assert [n.text for n in db.execute(select(Note)).scalars()] == ["a1"]
    n = Note(text="auto")  # tenant stamped automatically
    db.add(n)
    db.flush()
    assert n.tenant_id == tenant_a
    db.add(Note(tenant_id=tenant_b, text="evil"))
    with pytest.raises(Forbidden):
        db.flush()
    db.rollback()
    db.info["tenant_id"] = tenant_b
    assert [n.text for n in db.execute(select(Note)).scalars()] == ["b1"]


def test_session_scope_commits_and_rolls_back(session_factory, tenant_a):
    Base.metadata.create_all(session_factory.kw["bind"])
    with session_scope(session_factory, tenant_id=tenant_a) as s:
        s.add(Note(text="kept"))
    with pytest.raises(NotFound), session_scope(session_factory, tenant_id=tenant_a) as s:
        s.add(Note(text="dropped"))
        s.flush()
        raise NotFound()
    with session_scope(session_factory, tenant_id=tenant_a) as s:
        assert [n.text for n in s.execute(select(Note)).scalars()] == ["kept"]


def test_keyset_pagination(db, tenant_a):
    Base.metadata.create_all(db.get_bind())
    base = datetime(2030, 1, 1, tzinfo=UTC)
    for i in range(7):
        db.add(Note(tenant_id=tenant_a, text=f"n{i}", created_at=base + timedelta(seconds=i // 2)))  # ties
    db.commit()
    seen, cursor = [], None
    while True:
        rows, cursor = pagination.paginate(db, select(Note), Note, limit=3, cursor=cursor)
        seen += [r.text for r in rows]
        if not cursor:
            break
    assert len(seen) == 7 and len(set(seen)) == 7
    with pytest.raises(ValidationFailed):
        pagination.decode_cursor("garbage!!")


def test_sse_roundtrip():
    body = sse_event("meta", {"a": 1}, id=1) + ": ping\n\n" + sse_event("done", {"ok": True}, id=2)
    ev = parse_sse(body)
    assert [e["event"] for e in ev] == ["meta", "done"] and ev[0]["data"] == {"a": 1} and ev[1]["id"] == "2"


def test_idempotency_guard(settings, tenant_a, make_ctx):
    app = create_app(settings)
    ctx = make_ctx(["owner"])
    router = APIRouter()
    calls = []

    @router.post("/_t/create")
    def create(request: Request, payload: dict, db=Depends(get_tenant_db)):
        guard = IdempotencyGuard(db, ctx, request, str(sorted(payload.items())))
        if guard.replay is not None:
            return guard.replay
        calls.append(1)
        return guard.store(201, {"n": len(calls)})

    app.include_router(router)
    from aurora.deps import get_auth_context
    app.dependency_overrides[get_auth_context] = lambda: ctx
    with TestClient(app) as c:
        h = {"Idempotency-Key": "k1"}
        r1 = c.post("/_t/create", json={"a": 1}, headers=h)
        r2 = c.post("/_t/create", json={"a": 1}, headers=h)
        assert r1.status_code == r2.status_code == 201 and r2.json() == {"n": 1}
        assert r2.headers["idempotent-replayed"] == "true" and len(calls) == 1
        r3 = c.post("/_t/create", json={"a": 2}, headers=h)
        assert r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_key_reuse"
        assert c.post("/_t/create", json={"a": 1}).json() == {"n": 2}  # no key => always executes


def test_file_sqlite_engine_uses_wal(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/x.db")
    f = make_session_factory(e)
    with f() as s:
        assert s.connection().exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"


def test_discovery_mounts_router_runs_hooks_and_isolates_failures(tmp_path, monkeypatch, settings):
    import sys

    import aurora
    from aurora import main as main_mod
    from aurora.modules import ModuleSpec

    for name, files in {
        "zz_ok": {"router.py": "from fastapi import APIRouter\nrouter = APIRouter()\n"
                               "@router.get('/zz/ping')\ndef ping():\n    return {'pong': True}\n",
                  "hooks.py": "started = []\ndef install(app):\n    app.state.zz_installed = True\n"
                              "def on_startup(app):\n    started.append(1)\n"},
        "zz_broken": {"router.py": "raise RuntimeError('boom at import')\n"},
        "zz_norouter": {"router.py": "x = 1\n"},
    }.items():
        pkg = tmp_path / name
        pkg.mkdir()
        (pkg / "__init__.py").write_text("")
        for fn, body in files.items():
            (pkg / fn).write_text(body)
    # make `aurora.zz_*` importable from tmp_path
    monkeypatch.setattr(aurora, "__path__", [*aurora.__path__, str(tmp_path)])
    specs = tuple(ModuleSpec(n, n, "") for n in ("zz_ok", "zz_broken", "zz_norouter", "zz_absent"))
    monkeypatch.setattr(main_mod, "MODULES", specs)
    app = create_app(settings)
    st = {m.name: m for m in app.state.module_status}
    assert [st[n].status for n in ("zz_ok", "zz_broken", "zz_norouter", "zz_absent")] == ["loaded", "error", "error", "skipped"]
    assert "boom at import" in st["zz_broken"].detail and app.state.zz_installed
    with TestClient(app) as c:
        assert c.get("/api/v1/zz/ping").json() == {"pong": True}
        assert sys.modules["aurora.zz_ok.hooks"].started == [1]
    strict = settings.model_copy(update={"strict_modules": True})
    with pytest.raises(RuntimeError):
        create_app(strict)
