from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

import pytest
from aurora.audit import service as audit_service
from aurora.backups import crypto, service, sqlite_ops
from aurora.backups.task_kinds import KINDS
from aurora.config import Settings
from aurora.errors import AppError

BASE = "/api/v1/backups"


_SF: dict = {}


@pytest.fixture(autouse=True)
def _bind(session_factory, tenant_a):
    _SF["sf"], _SF["t"] = session_factory, tenant_a


def _seed(_c, n: int) -> None:
    from aurora.budgets.models import UsageRecord
    from aurora.clock import utcnow

    with _SF["sf"]() as s:
        for _ in range(n):
            s.add(UsageRecord(tenant_id=_SF["t"], created_at=utcnow(), tokens=1))
        s.commit()


def _budget_count(_c) -> int:
    from aurora.budgets.models import UsageRecord
    from sqlalchemy import func, select

    with _SF["sf"]() as s:
        s.info["tenant_id"] = _SF["t"]
        return s.execute(select(func.count()).select_from(UsageRecord)).scalar_one()


def _create(c, **kw):
    r = c.post(BASE, json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def _actions(db, tenant) -> set[str]:
    rows, _ = audit_service.query_events(db, tenant, action="backup.", limit=200)
    return {r.action for r in rows}


def test_create_encrypted_by_default_and_not_plaintext(authed_client, settings: Settings):
    _seed(authed_client, 3)
    b = _create(authed_client, label="nightly")
    assert b["status"] == "completed" and b["encrypted"] is True and b["kind"] == "sqlite"
    assert b["table_counts"] == {} and b["size_bytes"] > 0 and len(b["sha256"]) == 64
    assert "file_name" not in b and b["availability"] == "available"
    f = next(settings.backups_path.glob("*.aurbk"))
    raw = f.read_bytes()
    assert raw.startswith(crypto.MAGIC) and b"SQLite format 3" not in raw


def test_create_unencrypted_is_sqlite_file(authed_client, settings: Settings):
    b = _create(authed_client, encrypt=False)
    assert b["encrypted"] is False
    f = next(settings.backups_path.glob(f"{b['id']}.db"))
    assert f.read_bytes().startswith(b"SQLite format 3")


def test_verify_restores_and_compares_counts(authed_client):
    _seed(authed_client, 2)
    b = _create(authed_client)
    r = authed_client.post(f"{BASE}/{b['id']}/verify")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["ok"] is True and v["mismatches"] == {}
    assert v["expected_counts"] == {} and v["restored_counts"] == {}  # platform-wide counts are never exposed
    got = authed_client.get(f"{BASE}/{b['id']}").json()
    assert got["status"] == "verified" and got["verified_at"]


def test_scratch_restore_row_counts_and_live_untouched(authed_client):
    _seed(authed_client, 4)
    b = _create(authed_client)
    _seed(authed_client, 2)  # changes after the backup
    r = authed_client.post(f"{BASE}/{b['id']}/restore", json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["target"] == "scratch" and out["ok"] is True
    assert out["restored_counts"] == {} and out["restored_path"] is None
    assert _budget_count(authed_client) == 6  # live DB untouched
    assert not list(service.cfg().backups_path.glob("scratch/*.db"))  # decrypted scratch copy removed


def test_tamper_detected(authed_client, settings: Settings):
    b = _create(authed_client)
    f = next(settings.backups_path.glob("*.aurbk"))
    data = bytearray(f.read_bytes())
    data[-10] ^= 0xFF
    f.write_bytes(bytes(data))
    v = authed_client.post(f"{BASE}/{b['id']}/verify").json()
    assert v["ok"] is False and "checksum" in v["detail"]
    assert authed_client.post(f"{BASE}/{b['id']}/restore", json={}).status_code == 409


def test_in_place_restore_disabled_on_tenant_api(authed_client):
    b = _create(authed_client)
    r = authed_client.post(f"{BASE}/{b['id']}/restore", json={"target": "in_place"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "operator_only"
    assert authed_client.get(f"{BASE}/{b['id']}").json()["table_counts"] == {}


def test_in_place_restore_needs_approval_and_stop(authed_client, make_ctx, as_user, owner_ctx, db, monkeypatch):
    monkeypatch.setattr(service, "_INPLACE_OPERATOR_ONLY_OVERRIDE", True)  # operator tooling path
    c = authed_client
    _seed(c, 3)
    b = _create(c)
    _seed(c, 2)
    assert _budget_count(c) == 5
    url = f"{BASE}/{b['id']}/restore"
    # 1. no approval -> approval is requested, nothing restored
    r = c.post(url, json={"target": "in_place"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    aid = r.json()["error"]["details"]["approval_id"]
    assert _budget_count(c) == 5
    # 2. self-approval is refused
    assert c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code in (403, 409)
    # 3. a different user approves
    approver = make_ctx(["owner"])
    as_user(approver)
    assert c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 200
    as_user(owner_ctx)
    # 4. approved but STOP not engaged -> refused
    r = c.post(url, json={"target": "in_place", "approval_id": aid})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stop_required"
    assert _budget_count(c) == 5
    # 5. approval bound to the exact backup: another backup id cannot use it
    other = _create(c)
    assert c.post("/api/v1/security/stop", json={"reason": "restore drill"}).status_code == 200
    r = c.post(f"{BASE}/{other['id']}/restore", json={"target": "in_place", "approval_id": aid})
    assert r.status_code == 403
    # 6. STOP + exact approval -> restored, single use
    r = c.post(url, json={"target": "in_place", "approval_id": aid})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True and _budget_count(c) == 3
    from aurora.security import service as sec

    sec.clear_stop_cache()
    assert "backup.restore" in _actions(db, owner_ctx.tenant_id)


def test_postgres_reports_unavailable(authed_client, db, owner_ctx):
    b = _create(authed_client, kind="postgres")
    assert b["status"] == "failed" and b["availability"] in ("unavailable", "unverified")
    assert "Postgres" in b["error"] or "PostgreSQL" in b["error"]
    assert authed_client.post(f"{BASE}/{b['id']}/verify").status_code == 409


def test_retention_and_rotate_with_approval(authed_client, make_ctx, as_user, owner_ctx, settings: Settings):
    c = authed_client
    assert c.get(f"{BASE}/retention").json() == {"keep_last": 7, "keep_days": None}
    assert c.put(f"{BASE}/retention", json={"keep_last": 0}).status_code == 422
    assert c.put(f"{BASE}/retention", json={"keep_last": 2}).json() == {"keep_last": 2, "keep_days": None}
    ids = [_create(c, label=str(i))["id"] for i in range(4)]
    # nothing is deleted without an approval
    r = c.post(f"{BASE}/rotate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    assert len(list(settings.backups_path.glob("*.aurbk"))) == 4
    aid = r.json()["error"]["details"]["approval_id"]
    as_user(make_ctx(["owner"]))
    c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"})
    as_user(owner_ctx)
    r = c.post(f"{BASE}/rotate")
    assert r.status_code == 200, r.text
    assert r.json()["kept"] == 2 and set(r.json()["deleted"]) == set(ids[:2])
    assert len(list(settings.backups_path.glob("*.aurbk"))) == 2
    assert {b["id"] for b in c.get(BASE).json()["items"]} == set(ids[2:])
    assert c.get(f"{BASE}/{ids[0]}").json()["status"] == "deleted"
    assert c.post(f"{BASE}/rotate").json() == {"deleted": [], "kept": 2}


def test_keep_days_protects_recent(authed_client):
    c = authed_client
    c.put(f"{BASE}/retention", json={"keep_last": 1, "keep_days": 30})
    for _ in range(3):
        _create(c)
    assert c.post(f"{BASE}/rotate").json()["deleted"] == []


def test_delete_requires_approval(authed_client, make_ctx, as_user, owner_ctx, settings: Settings):
    c = authed_client
    b = _create(c)
    r = c.delete(f"{BASE}/{b['id']}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    assert any(settings.backups_path.glob("*.aurbk"))
    aid = r.json()["error"]["details"]["approval_id"]
    as_user(make_ctx(["owner"]))
    c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"})
    as_user(owner_ctx)
    assert c.delete(f"{BASE}/{b['id']}").status_code == 204
    assert not any(settings.backups_path.glob("*.aurbk"))
    assert c.delete(f"{BASE}/{b['id']}").status_code == 404


def test_rbac(client, as_user, make_ctx):
    viewer = make_ctx(permissions={"backups:read"})
    as_user(viewer)
    assert client.get(BASE).status_code == 200 and client.get(f"{BASE}/retention").status_code == 200
    bid = uuid.uuid4()
    for r in (client.post(BASE, json={}), client.put(f"{BASE}/retention", json={"keep_last": 1}),
              client.post(f"{BASE}/rotate"), client.post(f"{BASE}/{bid}/verify"),
              client.post(f"{BASE}/{bid}/restore", json={}), client.delete(f"{BASE}/{bid}")):
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    as_user(make_ctx(permissions={"backups:create"}))
    assert client.post(f"{BASE}/{bid}/restore", json={}).status_code == 403  # create != restore
    assert client.post(BASE, json={"bogus": 1}).status_code == 422


def test_tenant_isolation(authed_client, as_user, make_ctx, tenant_b):
    b = _create(authed_client)
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{BASE}/{b['id']}").status_code == 404
    assert authed_client.post(f"{BASE}/{b['id']}/verify").status_code == 404
    assert authed_client.post(f"{BASE}/{b['id']}/restore", json={}).status_code == 404
    assert authed_client.delete(f"{BASE}/{b['id']}").status_code == 404
    assert authed_client.get(BASE).json()["items"] == []
    assert authed_client.get(f"{BASE}/retention").json()["keep_last"] == 7


def test_stop_blocks_create(authed_client):
    authed_client.post("/api/v1/security/stop", json={"reason": "drill"})
    r = authed_client.post(BASE, json={})
    assert r.status_code == 423


def test_list_filter_and_audit(authed_client, db, owner_ctx):
    a = _create(authed_client)
    _create(authed_client, kind="postgres")
    assert len(authed_client.get(BASE).json()["items"]) == 2
    items = authed_client.get(BASE, params={"status": "failed"}).json()["items"]
    assert len(items) == 1 and items[0]["kind"] == "postgres"
    authed_client.post(f"{BASE}/{a['id']}/verify")
    authed_client.post(f"{BASE}/{a['id']}/restore", json={})
    authed_client.put(f"{BASE}/retention", json={"keep_last": 3})
    assert {"backup.create", "backup.verify", "backup.restore", "backup.retention.update"} <= _actions(db, owner_ctx.tenant_id)


def test_crypto_roundtrip_truncation_reorder_wrong_key(tmp_path: Path, settings: Settings):
    f = crypto.backup_fernet(settings)
    src = tmp_path / "s.bin"
    payload = b"x" * (crypto.CHUNK * 2 + 123)
    src.write_bytes(payload)
    enc, out = tmp_path / "e", tmp_path / "o"
    crypto.encrypt_file(src, enc, f)
    crypto.decrypt_file(enc, out, f)
    assert out.read_bytes() == payload
    data = enc.read_bytes()
    enc.write_bytes(data[: len(data) // 2])
    with pytest.raises(AppError):
        crypto.decrypt_file(enc, out, f)
    enc.write_bytes(data + b"z")
    with pytest.raises(AppError):
        crypto.decrypt_file(enc, out, f)
    enc.write_bytes(data)
    other = Settings(_env_file=None, env="test", secret_key="another-secret-key-0123456789-abcdefghijk")
    with pytest.raises(AppError) as ei:
        crypto.decrypt_file(enc, out, crypto.backup_fernet(other))
    assert ei.value.code == "backup_undecryptable"


def test_file_database_online_backup_and_in_place(tmp_path: Path):
    """Real on-disk SQLite: online backup while connected, then restore overwrites the live file's content."""
    from sqlalchemy import create_engine, text

    db_file = tmp_path / "live.db"
    eng = create_engine(f"sqlite:///{db_file}")
    with eng.begin() as cx:
        cx.execute(text("create table t (id integer primary key, v text)"))
        cx.execute(text("insert into t(v) values ('a'),('b'),('c')"))
    snap = tmp_path / "snap.db"
    sqlite_ops.snapshot(eng, snap)
    with eng.begin() as cx:
        cx.execute(text("insert into t(v) values ('d')"))
    assert sqlite_ops.table_counts_file(snap) == {"t": 3}
    assert sqlite_ops.table_counts_engine(eng) == {"t": 4}
    sqlite_ops.overwrite_live(eng, snap)
    assert sqlite_ops.table_counts_engine(eng) == {"t": 3}
    assert sqlite_ops.diff_counts({"t": 3}, {"t": 4}) == {"t": (3, 4)}


def test_task_kind_declared(settings: Settings):
    assert [k.kind for k in KINDS] == ["backups.create"]
    assert service.cfg() is not None


def test_retention_singleton_is_unique_per_tenant(client, session_factory, tenant_a) -> None:
    from aurora.backups.models import BackupRetention
    from sqlalchemy.exc import IntegrityError

    with session_factory() as s:
        s.add(BackupRetention(tenant_id=tenant_a, keep_last=3))
        s.commit()
        s.add(BackupRetention(tenant_id=tenant_a, keep_last=4))
        with pytest.raises(IntegrityError):
            s.commit()


def test_seed_columns_are_64_bit() -> None:
    from aurora.eval_bench.models import EvalBenchRun
    from aurora.experiments.models import ExperimentRun
    from sqlalchemy import BigInteger

    for col in (ExperimentRun.__table__.c.seed, EvalBenchRun.__table__.c.seed):
        assert isinstance(col.type, BigInteger)


def test_overwrite_live_times_out_instead_of_hanging(tmp_path: Path) -> None:
    from sqlalchemy import create_engine, text

    live, src = tmp_path / "live.db", tmp_path / "src.db"
    for p in (live, src):
        c = sqlite3.connect(p)
        c.execute("create table t(x)")
        c.commit()
        c.close()
    engine = create_engine(f"sqlite:///{live}")
    blocker = sqlite3.connect(live, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(Exception):  # noqa: B017, PT011 - TimeoutError or sqlite3.OperationalError, both bounded
            sqlite_ops.overwrite_live(engine, src, timeout=0.5)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    sqlite_ops.overwrite_live(engine, src, timeout=5)
    with engine.connect() as conn:
        assert conn.execute(text("select count(*) from t")).scalar() == 0
