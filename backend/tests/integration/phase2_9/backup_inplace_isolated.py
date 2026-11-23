"""In-place restore flows. NOT collected by the normal run: `test_backup_flow.py` launches them in a child interpreter with a
hard timeout, because on a file-backed SQLite database the endpoint never returns (see the GAP tests there)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient

from .helpers import API, audit_actions, err_code, ok
from .test_backup_flow import live_db, memory_ids_in, seed_memory


@pytest.fixture(autouse=True)
def _operator_mode(monkeypatch):
    from aurora.backups import service
    monkeypatch.setattr(service, "_INPLACE_OPERATOR_ONLY_OVERRIDE", True)


def test_in_place_restore_full_flow(authed_client: TestClient, app: Any, as_user: Callable[..., None],
                                                                      owner_ctx: AuthContext, make_ctx: Callable[..., AuthContext]) -> None:
    c = authed_client
    approver = make_ctx(["owner"], email="approver@example.test")
    original = seed_memory(c, 3)
    bk = ok(c.post(f"{API}/backups", json={"label": "restore-me"}))
    other = ok(c.post(f"{API}/backups", json={"label": "other"}))
    c.delete(f"{API}/memory/records/{original[0]}")
    seed_memory(c, 1, prefix="after")
    live_before = memory_ids_in(live_db(app))
    # 1. no approval: refused, an approval request is created (bound to this exact backup)
    r = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place"})
    assert r.status_code == 409 and err_code(r) == "approval_required"
    aid = r.json()["error"]["details"]["approval_id"]
    assert memory_ids_in(live_db(app)) == live_before
    # 2. an approval that is only pending cannot be used; the requester cannot approve it themselves
    assert c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 403
    as_user(approver)
    ok(c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}))
    as_user(owner_ctx)
    # 3. approved but STOP is not engaged: still refused, data untouched
    r = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place", "approval_id": aid})
    assert r.status_code == 409 and err_code(r) == "stop_required" and memory_ids_in(live_db(app)) == live_before
    # 4. the approval is bound to THIS backup: it cannot restore a different one
    ok(c.post(f"{API}/security/stop", json={"scope": "all", "reason": "restore window"}))
    try:
        wrong = c.post(f"{API}/backups/{other['id']}/restore", json={"target": "in_place", "approval_id": aid})
        assert wrong.status_code in (403, 409) and memory_ids_in(live_db(app)) == live_before
        # 5. correct backup + approval + STOP: the restore happens
        out = ok(c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place", "approval_id": aid}))
    finally:
        ok(c.post(f"{API}/security/stop/release"))
    assert out["ok"] is True and out["target"] == "in_place" and "previous state saved" in out["detail"]
    assert memory_ids_in(live_db(app)) == set(original)  # live data is the backup-time data again
    assert ok(c.get(f"{API}/memory/records/{original[0]}"))["id"] == original[0]  # visible through the API too
    pre = list((Path(app.state.settings.backups_path) / "pre_restore").glob(f"{bk['id']}-*.db"))
    assert len(pre) == 1 and memory_ids_in(pre[0]) == live_before  # the overwritten state was kept: the restore is reversible
    assert "backup.restore" in audit_actions(c)


def test_backup_record_survives_in_place_restore(authed_client: TestClient, app: Any, as_user: Callable[..., None], owner_ctx: AuthContext,
                                                 make_ctx: Callable[..., AuthContext]) -> None:
    """The restore itself works (with the hang worked around); afterwards the backup that was used must still be a known,
    listable backup, and the on-disk file must belong to a record (not be orphaned)."""
    c = authed_client
    approver = make_ctx(["owner"], email="approver@example.test")
    original = seed_memory(c, 2)
    bk = ok(c.post(f"{API}/backups", json={"label": "keeps-record"}))
    seed_memory(c, 1, prefix="after")
    aid = c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place"}).json()["error"]["details"]["approval_id"]
    as_user(approver)
    ok(c.post(f"{API}/security/approvals/{aid}/decide", json={"decision": "approve"}))
    as_user(owner_ctx)
    ok(c.post(f"{API}/security/stop", json={"scope": "all", "reason": "window one"}))
    try:
        assert ok(c.post(f"{API}/backups/{bk['id']}/restore", json={"target": "in_place", "approval_id": aid}))["ok"] is True
    finally:
        c.post(f"{API}/security/stop/release")
    assert memory_ids_in(live_db(app)) == set(original)  # the data restore itself is correct
    stored = Path(app.state.settings.backups_path) / f"{bk['id']}.aurbk"
    assert stored.exists()
    r = c.get(f"{API}/backups/{bk['id']}")
    assert r.status_code == 200, f"backup record is gone after restoring from it (GET -> {r.status_code}); file {stored.name} is orphaned"
