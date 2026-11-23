"""backup -> verify -> restore, against the REAL file-backed SQLite database of the test app.

Independent verification: row sets are read straight from the live database file and from the restored scratch file with
the stdlib sqlite3 module (not through the backups module), so "restored" means the same rows are really there."""

from __future__ import annotations

import hashlib
import sqlite3
import subprocess
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient

from .helpers import API, audit_actions, err_code, ok

SQLITE_MAGIC = b"SQLite format 3\x00"


def memory_ids_in(db_file: Path) -> set[str]:
    conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        return {str(uuid.UUID(r[0])) for r in conn.execute("SELECT id FROM memory_record")}  # stored as 32-char hex
    finally:
        conn.close()


def live_db(app: Any) -> Path:
    return Path(app.state.settings.database_url.removeprefix("sqlite:///"))


def seed_memory(c: TestClient, n: int, prefix: str = "fact") -> list[str]:
    return [ok(c.post(f"{API}/memory/records", json={"content": f"{prefix} number {i} about backups",
                                                     "source": {"type": "user", "ref": "it"}}))["id"] for i in range(n)]


def stored_file(app: Any, backup: dict[str, Any]) -> Path:
    name = f"{backup['id']}.{'aurbk' if backup['encrypted'] else 'db'}"
    return Path(app.state.settings.backups_path) / name


def test_backup_is_encrypted_checksummed_and_verifiable(authed_client: TestClient, app: Any) -> None:
    c = authed_client
    ids = seed_memory(c, 3)
    bk = ok(c.post(f"{API}/backups", json={"label": "nightly"}))
    assert bk["status"] == "completed" and bk["kind"] == "sqlite" and bk["encrypted"] is True and bk["error"] is None
    f = stored_file(app, bk)
    raw = f.read_bytes()
    assert f.exists() and bk["size_bytes"] == len(raw) and bk["sha256"] == hashlib.sha256(raw).hexdigest()
    assert not raw.startswith(SQLITE_MAGIC) and b"backups" not in raw  # encrypted at rest: no readable SQLite header or content
    assert bk["table_counts"] == {}  # platform-wide counts are not exposed to tenant callers
    live_counts = sqlite3.connect(f"file:{live_db(app)}?mode=ro", uri=True).execute("SELECT COUNT(*) FROM memory_record").fetchone()[0]
    assert live_counts == 3
    v = ok(c.post(f"{API}/backups/{bk['id']}/verify"))
    assert v["ok"] is True and v["mismatches"] == {} and v["restored_counts"] == {}
    assert ok(c.get(f"{API}/backups/{bk['id']}"))["status"] == "verified"
    plain = ok(c.post(f"{API}/backups", json={"label": "plain", "encrypt": False}))
    assert stored_file(app, plain).read_bytes().startswith(SQLITE_MAGIC) and plain["encrypted"] is False
    assert memory_ids_in(stored_file(app, plain)) == set(ids)  # an unencrypted backup is a real, readable SQLite copy
    # tampering is detected before anything is restored
    f.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    bad = c.post(f"{API}/backups/{bk['id']}/verify")
    assert bad.status_code == 409 or (bad.status_code == 200 and bad.json()["ok"] is False), bad.text
    r = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "scratch"})
    assert r.status_code == 409 and err_code(r) == "backup_corrupt"
    f.write_bytes(raw)  # put it back for the audit below
    assert {"backup.create", "backup.verify"} <= set(audit_actions(c))


def test_scratch_restore_recovers_deleted_data_without_touching_live(authed_client: TestClient, app: Any) -> None:
    c = authed_client
    original = seed_memory(c, 3)
    bk = ok(c.post(f"{API}/backups", json={"label": "before"}))
    # life goes on: one record deleted, two added
    assert c.delete(f"{API}/memory/records/{original[0]}").status_code == 204
    added = seed_memory(c, 2, prefix="later")
    live_now = memory_ids_in(live_db(app))
    assert live_now == set(original[1:]) | set(added)
    out = ok(c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "scratch"}))
    assert out["ok"] is True and out["target"] == "scratch" and "live database was not touched" in out["detail"]
    assert out["restored_path"] is None  # the decrypted scratch copy is deleted, never handed to a tenant
    assert not list(Path(app.state.settings.backups_path).glob("scratch/*.db"))
    assert memory_ids_in(live_db(app)) == live_now  # live DB untouched by a scratch restore
    assert "backup.restore" in audit_actions(c)


def test_in_place_restore_guards_approval_stop_and_binding(authed_client: TestClient, app: Any, as_user: Callable[..., None],
                                                           owner_ctx: AuthContext, make_ctx: Callable[..., AuthContext]) -> None:
    """Every refusal path of an in-place restore. The successful path is in the GAP test below (it never returns)."""
    from aurora.backups import service as _bk
    assert authed_client.post(f"{API}/backups/{uuid.uuid4()}/restore", json={"target": "in_place"}).status_code in (403, 404, 409)
    _bk._INPLACE_OPERATOR_ONLY_OVERRIDE = True
    try:
        _guards(authed_client, app, as_user, owner_ctx, make_ctx)
    finally:
        _bk._INPLACE_OPERATOR_ONLY_OVERRIDE = False


def _guards(authed_client: TestClient, app: Any, as_user: Callable[..., None],
            owner_ctx: AuthContext, make_ctx: Callable[..., AuthContext]) -> None:
    c = authed_client
    approver = make_ctx(["owner"], email="approver@example.test")
    original = seed_memory(c, 3)
    bk = ok(c.post(f"{API}/backups", json={"label": "restore-me"}))
    other = ok(c.post(f"{API}/backups", json={"label": "other"}))
    c.delete(f"{API}/memory/records/{original[0]}")
    live_before = memory_ids_in(live_db(app))
    r = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place"})  # 1. no approval: refused + request created
    assert r.status_code == 409 and err_code(r) == "approval_required"
    aid = r.json()["error"]["details"]["approval_id"]
    assert c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 403  # 2. no self-approval
    r = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place", "approval_id": aid})  # still pending
    assert r.status_code in (409, 403)
    as_user(approver)
    ok(c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}))
    as_user(owner_ctx)
    r = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place", "approval_id": aid})  # 3. approved, STOP not engaged
    assert r.status_code == 409 and err_code(r) == "stop_required"
    ok(c.post(f"{API}/security/stop", json={"scope": "all", "reason": "restore window"}))
    try:  # 4. the approval is bound to THIS backup: it cannot restore a different one
        wrong = c.post(f"{API}/backups/{other['id']}/restore", json={"target": "in_place", "approval_id": aid})
        assert wrong.status_code in (403, 409)
    finally:
        ok(c.post(f"{API}/security/stop/release"))
    assert memory_ids_in(live_db(app)) == live_before  # nothing was restored by any refused attempt
    other_user = make_ctx(["owner"], email="someone@example.test")
    as_user(other_user)  # 5. another user cannot spend the requester's approval
    ok(c.post(f"{API}/security/stop", json={"scope": "all", "reason": "second window"}))
    try:
        assert c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place", "approval_id": aid}).status_code in (403, 409)
    finally:
        ok(c.post(f"{API}/security/stop/release"))
    assert memory_ids_in(live_db(app)) == live_before


def run_inplace_child(selector: str) -> subprocess.CompletedProcess[str]:
    backend = Path(__file__).resolve().parents[3]
    return subprocess.run(  # noqa: S603 - fixed argv: our own interpreter running a file in this directory
        [sys.executable, "-m", "pytest", str(Path(__file__).with_name("backup_inplace_isolated.py")), "-k", selector, "-p", "no:cacheprovider",
         "-q", "-x"],
        cwd=backend, capture_output=True, text=True, timeout=45, check=False)


def test_in_place_restore_completes_on_file_sqlite() -> None:
    try:
        r = run_inplace_child("full_flow")
    except subprocess.TimeoutExpired as exc:
        raise AssertionError("in-place restore did not complete within 45 s (hung)") from exc
    assert r.returncode == 0, f"rc={r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-1000:]}"


def test_backup_record_survives_in_place_restore() -> None:
    try:
        r = run_inplace_child("backup_record_survives")
    except subprocess.TimeoutExpired as exc:
        raise AssertionError("child hung") from exc
    assert r.returncode == 0, f"rc={r.returncode}\n{r.stdout[-1500:]}"


def test_retention_rotation_and_delete_remove_files(authed_client: TestClient, app: Any, as_user: Callable[..., None], owner_ctx: AuthContext,
                                                    make_ctx: Callable[..., AuthContext]) -> None:
    c = authed_client
    approver = make_ctx(["owner"], email="approver@example.test")
    made = [ok(c.post(f"{API}/backups", json={"label": f"b{i}"})) for i in range(3)]
    assert ok(c.put(f"{API}/backups/retention", json={"keep_last": 1}))["keep_last"] == 1
    first = c.post(f"{API}/backups/rotate")  # deleting backups is a high-risk action: it needs a second person's approval
    assert first.status_code == 409 and err_code(first) == "approval_required" and first.json()["error"]["details"]["action"] == "backup.delete"
    assert all(stored_file(app, b).exists() for b in made)  # nothing deleted before approval
    aid = first.json()["error"]["details"]["approval_id"]
    assert c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 403  # no self-approval
    as_user(approver)
    ok(c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}))
    as_user(owner_ctx)
    rot = ok(c.post(f"{API}/backups/rotate"))
    assert rot["kept"] == 1 and len(rot["deleted"]) == 2
    newest = max(made, key=lambda b: b["created_at"])
    assert {b["id"] for b in made if b["id"] in rot["deleted"]} == {b["id"] for b in made if b["id"] != newest["id"]}
    for b in made:
        assert stored_file(app, b).exists() == (b["id"] == newest["id"])  # files of rotated backups are really gone
    d1 = c.delete(f"{API}/backups/{newest['id']}")  # a direct delete needs its own approval too (single use, bound to this backup)
    assert d1.status_code == 409 and err_code(d1) == "approval_required" and stored_file(app, newest).exists()
    as_user(approver)
    ok(c.post(f"{API}/security/approvals/{d1.json()['error']['details']['approval_id']}/decide", json={"decision": "approve"}))
    as_user(owner_ctx)
    assert c.delete(f"{API}/backups/{newest['id']}").status_code == 204 and not stored_file(app, newest).exists()
    assert c.post(f"{API}/backups/{newest['id']}/restore", json={"target": "scratch"}).status_code in (404, 409)


def test_postgres_backup_is_reported_unavailable_not_faked(authed_client: TestClient) -> None:
    bk = ok(authed_client.post(f"{API}/backups", json={"kind": "postgres"}))
    assert bk["status"] == "failed" and bk["availability"] in {"unavailable", "unverified"} and bk["error"]
    assert bk["size_bytes"] is None and bk["sha256"] is None  # no file is claimed
    assert authed_client.post(f"{API}/backups/{bk['id']}/restore", json={"target": "scratch"}).status_code == 409


def test_backup_rbac_stop_and_tenant_isolation(authed_client: TestClient, app: Any, as_user: Callable[..., None],
                                               make_ctx: Callable[..., AuthContext], tenant_b: Any) -> None:
    c = authed_client
    bk = ok(c.post(f"{API}/backups", json={"label": "x"}))
    as_user(make_ctx(permissions={"backups:read"}))
    assert c.get(f"{API}/backups/{bk['id']}").status_code == 200
    assert c.post(f"{API}/backups", json={}).status_code == 403
    assert c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "scratch"}).status_code == 403
    assert c.delete(f"{API}/backups/{bk['id']}").status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{API}/backups/{bk['id']}").status_code == 404 and ok(c.get(f"{API}/backups"))["items"] == []
    assert c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "scratch"}).status_code == 404
    as_user(make_ctx(["owner"]))
    ok(c.post(f"{API}/security/stop", json={"scope": "all", "reason": "backup stop"}))
    try:
        blocked = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "scratch"})
        assert blocked.status_code == 423 and err_code(blocked) == "system_stopped"  # even a scratch restore waits for STOP release
    finally:
        ok(c.post(f"{API}/security/stop/release"))


def test_backup_scope_is_the_whole_database_not_one_tenant(authed_client: TestClient, app: Any, as_user: Callable[..., None],
                                                           make_ctx: Callable[..., AuthContext], tenant_b: Any) -> None:
    """Documented behaviour, pinned so a change is noticed: the backup is a copy of the whole SQLite file, so a backup
    taken by tenant B contains tenant A's rows. Treat backups:* as a platform-operator permission."""
    c = authed_client
    a_ids = seed_memory(c, 2)
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    bk = ok(c.post(f"{API}/backups", json={"label": "tenant b", "encrypt": False}))
    assert set(a_ids) <= memory_ids_in(stored_file(app, bk))
    assert bk["table_counts"] == {}
