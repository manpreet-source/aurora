from __future__ import annotations

import hashlib
import hmac
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from aurora import registry
from aurora.audit import service as audit
from aurora.contracts.common import AuthContext
from aurora.contracts.notifications import NotificationEnvelope, NotificationKind, Severity
from aurora.contracts.protocols import SERVICE_NOTIFICATIONS
from aurora.core_auth.models import User
from aurora.notifications import webhooks
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

P = "/api/v1/notifications"
Maker = Callable[..., AuthContext]


def add_user(db: Session, tenant: uuid.UUID, roles: list[str], email: str | None = None) -> uuid.UUID:
    uid = uuid.uuid4()
    db.add(User(id=uid, tenant_id=tenant, email=email or f"{uid}@example.test", password_hash="x",
                display_name="U", roles=roles, is_active=True))
    db.commit()
    return uid


def env(**kw: Any) -> NotificationEnvelope:
    return NotificationEnvelope(**{"kind": NotificationKind.system, "title": "hello", **kw})


@pytest.fixture
def sink(client: TestClient) -> Any:
    s = registry.get_service(SERVICE_NOTIFICATIONS)
    assert s is not None
    return s


def test_sink_registered_and_direct_delivery(authed_client: TestClient, sink: Any, db: Session,
                                             owner_ctx: AuthContext) -> None:
    assert sink.notify(db, owner_ctx.tenant_id, env(user_id=owner_ctx.user_id, source_ref="a1")) == 1
    db.commit()
    assert authed_client.get(f"{P}/unread-count").json() == {"unread": 1}
    page = authed_client.get(P).json()
    assert page["items"][0]["title"] == "hello" and page["items"][0]["read_at"] is None
    # dedupe on source_ref
    assert sink.notify(db, owner_ctx.tenant_id, env(user_id=owner_ctx.user_id, source_ref="a1")) == 0


def test_read_state_filters_and_isolation(authed_client: TestClient, sink: Any, db: Session, owner_ctx: AuthContext,
                                          make_ctx: Maker, as_user: Callable[..., None], tenant_b: uuid.UUID) -> None:
    for i in range(3):
        sink.notify(db, owner_ctx.tenant_id, env(user_id=owner_ctx.user_id, source_ref=str(i),
                                                 kind=NotificationKind.backup if i == 0 else NotificationKind.system))
    db.commit()
    items = authed_client.get(P).json()["items"]
    r = authed_client.post(f"{P}/{items[0]['id']}/read")
    assert r.status_code == 200 and r.json()["read_at"] is not None
    assert authed_client.get(f"{P}/unread-count").json()["unread"] == 2
    assert len(authed_client.get(P, params={"unread": "true"}).json()["items"]) == 2
    assert len(authed_client.get(P, params={"kind": "backup"}).json()["items"]) == 1
    assert authed_client.get(P, params={"kind": "bogus"}).status_code == 422
    assert len(authed_client.get(P, params={"limit": 1}).json()["items"]) == 1
    # another user (same tenant) and another tenant cannot see or read them
    for other in (make_ctx(["owner"]), make_ctx(["owner"], tenant_id=tenant_b)):
        as_user(other)
        assert authed_client.get(P).json()["items"] == []
        assert authed_client.post(f"{P}/{items[1]['id']}/read").status_code == 404
    as_user(owner_ctx)
    assert authed_client.post(f"{P}/read-all").status_code == 200
    assert authed_client.get(f"{P}/unread-count").json()["unread"] == 0


def test_audit_written_for_mutations(authed_client: TestClient, sink: Any, db: Session, owner_ctx: AuthContext) -> None:
    sink.notify(db, owner_ctx.tenant_id, env(user_id=owner_ctx.user_id))
    db.commit()
    authed_client.post(f"{P}/read-all")
    authed_client.put(f"{P}/preferences", json={"channels": {}})
    ev = authed_client.get("/api/v1/audit/events", params={"limit": 50}).json()["items"]
    actions = {e["action"] for e in ev}
    assert {"notifications.read_all", "notifications.preferences.update"} <= actions


def test_preferences(authed_client: TestClient, sink: Any, db: Session, owner_ctx: AuthContext) -> None:
    assert authed_client.get(f"{P}/preferences").json() == {"channels": {}, "min_severity": "info"}
    r = authed_client.put(f"{P}/preferences", json={"channels": {"backup": {"in_app": False, "webhook": False}},
                                                    "min_severity": "warning"})
    assert r.status_code == 200 and r.json()["channels"]["backup"]["in_app"] is False
    assert authed_client.put(f"{P}/preferences", json={"channels": {"nope": {}}}).status_code == 422
    uid = owner_ctx.user_id
    assert sink_count(db, owner_ctx, env(user_id=uid, kind=NotificationKind.backup, source_ref="b")) == 0
    # below severity floor
    assert sink_count(db, owner_ctx, env(user_id=uid, severity=Severity.info, source_ref="c")) == 0
    assert sink_count(db, owner_ctx, env(user_id=uid, severity=Severity.warning, source_ref="d")) == 1
    # critical bypasses opt-outs
    assert sink_count(db, owner_ctx, env(user_id=uid, kind=NotificationKind.backup, severity=Severity.critical,
                                         source_ref="e")) == 1


def sink_count(db: Session, ctx: AuthContext, e: NotificationEnvelope) -> int:
    s = registry.get_service(SERVICE_NOTIFICATIONS)
    n = s.notify(db, ctx.tenant_id, e)
    db.commit()
    return int(n)


def test_permission_based_fanout(authed_client: TestClient, sink: Any, db: Session, tenant_a: uuid.UUID,
                                 tenant_b: uuid.UUID) -> None:
    op = add_user(db, tenant_a, ["operator"])
    viewer = add_user(db, tenant_a, ["viewer"])
    other = add_user(db, tenant_b, ["owner"])
    n = sink.notify(db, tenant_a, env(kind=NotificationKind.approval_requested, source_ref="x"))
    db.commit()
    assert n == 1  # only the operator holds security:approve (no owner row in tenant A)
    from aurora.notifications.models import NotificationRow
    rows = db.query(NotificationRow).all()
    assert {r.user_id for r in rows} == {op} and viewer not in {r.user_id for r in rows} and other not in {r.user_id for r in rows}


def test_event_handlers_and_unknown_tenant(authed_client: TestClient, db: Session, owner_ctx: AuthContext,
                                           tenant_a: uuid.UUID) -> None:
    uid = add_user(db, tenant_a, ["operator"])
    registry.emit("task.failed", {"tenant_id": str(tenant_a), "task_id": "t1", "kind": "x.y", "user_id": str(uid),
                                  "error": "boom"})
    registry.emit("task.failed", {"tenant_id": "not-a-uuid"})  # must not raise
    registry.emit("learning.report_created", {"tenant_id": str(tenant_a), "report_id": "r1", "kind": "daily"})
    from aurora.notifications.models import NotificationRow
    db.expire_all()
    rows = db.query(NotificationRow).all()
    assert [(r.kind, r.user_id) for r in rows if r.kind == "task_failed"] == [("task_failed", uid)]
    assert any(r.kind == "learning_report" and r.user_id == uid for r in rows)  # operator has learning:read


def test_audit_tail_creates_notifications_once(authed_client: TestClient, db: Session, owner_ctx: AuthContext) -> None:
    audit.record(db, owner_ctx, "task.fail", resource_type="task", resource_id="task-1", outcome="failure",
                 details={"kind": "k", "attempt": 1, "error": "bad"})
    audit.record(db, owner_ctx, "security.stop.engage", resource_type="stop", details={"scope": "global"})
    db.commit()
    first = authed_client.get(P).json()["items"]
    kinds = sorted(i["kind"] for i in first)
    assert kinds == ["security_finding", "task_failed"] or "task_failed" in kinds
    again = authed_client.get(P).json()["items"]
    assert len(again) == len(first)  # idempotent


def test_security_and_no_secrets(authed_client: TestClient) -> None:
    r = authed_client.post(f"{P}/webhooks", json={"url": "http://127.0.0.1/hook", "secret": "s" * 20})
    assert r.status_code == 400
    for bad in ("http://localhost/x", "http://169.254.169.254/", "ftp://example.com/", "http://u:p@example.com/",
                "http://10.0.0.5/", "http://[::1]/", "https://example.com:22/"):
        assert authed_client.post(f"{P}/webhooks", json={"url": bad, "secret": "s" * 20}).status_code == 400, bad
    ev = authed_client.get("/api/v1/audit/events", params={"action": "notifications.webhook.create"}).json()["items"]
    assert ev and all(e["outcome"] == "denied" for e in ev)


class Transport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str], bytes]] = []
        self.ips = ["93.184.216.34"]
        self.code = 200


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> Transport:
    t = Transport()
    monkeypatch.setattr(webhooks, "resolve", lambda host, port: t.ips)

    def fake_send(target: webhooks.Target, ip: str, headers: dict[str, str], body: bytes) -> int:
        t.calls.append((ip, headers, body))
        return t.code
    monkeypatch.setattr(webhooks, "send", fake_send)
    return t


def mk_hook(c: TestClient, **kw: Any) -> dict[str, Any]:
    r = c.post(f"{P}/webhooks", json={"url": "https://hooks.example.com/in", "secret": "super-secret-key-123", **kw})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_webhook_crud_signed_test_delivery(authed_client: TestClient, transport: Transport) -> None:
    h = mk_hook(authed_client, kinds=["backup"], description="d")
    assert "secret" not in h and h["has_secret"] is True and h["last_status"] == "never"
    assert "super-secret" not in authed_client.get(f"{P}/webhooks").text
    r = authed_client.post(f"{P}/webhooks/{h['id']}/test")
    assert r.json() == {"status": "delivered", "http_status": 200, "detail": ""}
    ip, headers, body = transport.calls[0]
    assert ip == "93.184.216.34"
    exp = "sha256=" + hmac.new(b"super-secret-key-123", headers["X-Aurora-Timestamp"].encode() + b"." + body,
                               hashlib.sha256).hexdigest()
    assert headers["X-Aurora-Signature"] == exp
    assert authed_client.get(f"{P}/webhooks").json()[0]["last_status"] == "delivered"
    transport.code = 500
    assert authed_client.post(f"{P}/webhooks/{h['id']}/test").json()["status"] == "failed"
    transport.code = 302  # redirects are never followed
    assert "redirects" in authed_client.post(f"{P}/webhooks/{h['id']}/test").json()["detail"]
    assert authed_client.delete(f"{P}/webhooks/{h['id']}").status_code == 204
    assert authed_client.post(f"{P}/webhooks/{h['id']}/test").status_code == 404


def test_webhook_ssrf_blocked_at_delivery_and_dns_rebinding(authed_client: TestClient, transport: Transport) -> None:
    h = mk_hook(authed_client)
    transport.ips = ["93.184.216.34", "10.1.2.3"]  # any private answer taints the host
    r = authed_client.post(f"{P}/webhooks/{h['id']}/test").json()
    assert r["status"] == "blocked_ssrf" and transport.calls == []
    transport.ips = ["169.254.169.254"]
    assert authed_client.post(f"{P}/webhooks/{h['id']}/test").json()["status"] == "blocked_ssrf"
    transport.ips = ["::ffff:127.0.0.1"]
    assert authed_client.post(f"{P}/webhooks/{h['id']}/test").json()["status"] == "blocked_ssrf"


def test_webhook_rbac_and_tenant_isolation(authed_client: TestClient, transport: Transport, make_ctx: Maker,
                                           as_user: Callable[..., None], owner_ctx: AuthContext,
                                           tenant_b: uuid.UUID) -> None:
    h = mk_hook(authed_client)
    as_user(make_ctx(["viewer"]))
    assert authed_client.get(f"{P}/webhooks").status_code == 403
    assert authed_client.post(f"{P}/webhooks", json={"url": "https://x.example.com", "secret": "s" * 20}).status_code == 403
    assert authed_client.delete(f"{P}/webhooks/{h['id']}").status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{P}/webhooks").json() == []
    assert authed_client.delete(f"{P}/webhooks/{h['id']}").status_code == 404
    assert authed_client.post(f"{P}/webhooks/{h['id']}/test").status_code == 404


def test_webhook_fanout_respects_user_opt_in_and_kind_filter(authed_client: TestClient, transport: Transport,
                                                             sink: Any, db: Session, owner_ctx: AuthContext) -> None:
    mk_hook(authed_client, kinds=["backup"])
    uid = owner_ctx.user_id
    # no opt-in -> inbox only
    registry.emit("backup.completed", {"tenant_id": str(owner_ctx.tenant_id), "backup_id": "b0"})
    assert transport.calls == []
    authed_client.put(f"{P}/preferences", json={"channels": {"backup": {"in_app": True, "webhook": True}}})
    # emit targets permission holders; owner row must exist in core_auth_user
    db.add(User(id=uid, tenant_id=owner_ctx.tenant_id, email="o@example.test", password_hash="x", display_name="O",
                roles=["owner"], is_active=True))
    db.commit()
    registry.emit("backup.completed", {"tenant_id": str(owner_ctx.tenant_id), "backup_id": "b1"})
    assert len(transport.calls) == 1
    registry.emit("release.rolled_back", {"tenant_id": str(owner_ctx.tenant_id), "release_id": "r"})  # kind=system
    assert len(transport.calls) == 1
    import json
    assert json.loads(transport.calls[0][2])["kind"] == "backup"
    assert "data" not in json.loads(transport.calls[0][2])


def test_requires_auth(client: TestClient) -> None:
    assert client.get(P).status_code in (401, 403)
    assert client.get(f"{P}/webhooks").status_code in (401, 403)
