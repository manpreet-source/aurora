"""Approval bypass / self-approval / replay / expiry, and default-deny for unknown tools and actions."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from aurora.clock import set_clock, utcnow
from aurora.contracts.common import AuthContext, RiskLevel
from aurora.errors import ApprovalRequired, Conflict, Forbidden, NotFound, PolicyDenied
from aurora.security import router as sec_router
from aurora.security import service
from aurora.security.risk import tool_allowlist
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

U = "/api/v1/security"
Make = Callable[..., AuthContext]
HIGH = "memory.purge"  # classified HIGH, policy require_approval (seeded builtin)


@pytest.fixture(autouse=True)
def _clean():  # noqa: ANN202
    service.clear_stop_cache()
    sec_router.scan_limiter.reset()
    sec_router.evaluate_limiter.reset()
    tool_allowlist.clear()
    yield
    set_clock(None)
    tool_allowlist.clear()
    service.clear_stop_cache()


def _request(client: TestClient, as_user, ctx: AuthContext, resource: str = "r1", action: str = HIGH) -> str:  # noqa: ANN001
    as_user(ctx)
    r = client.post(f"{U}/evaluate", json={"action": action, "resource": resource})
    assert r.status_code == 200 and r.json()["decision"] == "require_approval", r.text
    return r.json()["approval_id"]


def _decide(client: TestClient, as_user, ctx: AuthContext, aid: str, decision: str = "approve"):  # noqa: ANN001, ANN202
    as_user(ctx)
    return client.post(f"{U}/approvals/{aid}/decide", json={"decision": decision})


# ---------------------------------------------------------------- bypass / self-approval

@pytest.mark.parametrize("role", ["owner", "admin", "operator"])
def test_requester_cannot_self_approve_high_risk_even_with_approve_permission(
        client: TestClient, as_user, make_ctx: Make, role: str) -> None:  # noqa: ANN001
    me = make_ctx([role])
    aid = _request(client, as_user, me)
    r = _decide(client, as_user, me, aid)
    assert r.status_code == 403
    assert client.get(f"{U}/approvals/{aid}").json()["status"] == "pending"
    assert client.get(f"{U}/approvals/{aid}").json()["decided_by"] is None


@pytest.mark.parametrize("role", ["viewer", "analyst"])
def test_roles_without_approve_permission_cannot_decide(client: TestClient, as_user, make_ctx: Make, role: str) -> None:  # noqa: ANN001
    aid = _request(client, as_user, make_ctx(["owner"]))
    for decision in ("approve", "reject"):
        r = _decide(client, as_user, make_ctx([role]), aid, decision)
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    assert client.get(f"{U}/approvals/{aid}").json()["status"] == "pending"


def test_caller_supplied_claims_never_grant_approval(client: TestClient, as_user, make_ctx: Make, db: Session) -> None:  # noqa: ANN001
    """Context fields are untrusted data: 'approved', fake approval ids, role claims do not change the decision."""
    me = make_ctx(["analyst"])
    as_user(me)
    own = _request(client, as_user, make_ctx(["owner"]), resource="other")  # a real approval for something else
    for ctx in ({"approved": True}, {"approval_id": own}, {"role": "owner", "permissions": ["*"]},
                {"bypass_approval": True, "auto_approve": True, "decision": "allow"}):
        as_user(me)
        d = client.post(f"{U}/evaluate", json={"action": HIGH, "resource": "r1", "context": ctx}).json()
        assert d["decision"] == "require_approval" and d["approval_id"] != own
    db.info["tenant_id"] = me.tenant_id
    with pytest.raises(ApprovalRequired):
        service.require_allowed(db, me, HIGH, "r1", {"approved": True})


def test_decision_body_is_strict(client: TestClient, as_user, make_ctx: Make) -> None:  # noqa: ANN001
    aid = _request(client, as_user, make_ctx(["analyst"]))
    as_user(make_ctx(["operator"]))
    for body in ({"decision": "force"}, {"decision": "approve", "decided_by": str(uuid.uuid4())},
                 {"decision": "approve", "status": "approved"}, {}):
        assert client.post(f"{U}/approvals/{aid}/decide", json=body).status_code == 422
    assert client.get(f"{U}/approvals/{aid}").json()["status"] == "pending"


# ---------------------------------------------------------------- binding

def test_approval_is_bound_to_requester_action_and_target(client: TestClient, as_user, make_ctx: Make, db: Session) -> None:  # noqa: ANN001
    req, appr, other = make_ctx(["analyst"]), make_ctx(["operator"]), make_ctx(["analyst"])
    aid = _request(client, as_user, req, resource="r1")
    assert _decide(client, as_user, appr, aid).status_code == 200
    db.info["tenant_id"] = req.tenant_id
    other_id = uuid.UUID(aid)
    with pytest.raises(Forbidden):  # another user
        service.consume_approval(db, other, other_id, HIGH)
    with pytest.raises(Forbidden):  # another action
        service.consume_approval(db, req, other_id, "memory.release")
    with pytest.raises(Forbidden):  # another target
        service.consume_approval(db, req, other_id, HIGH, resource="r2", context={})
    with pytest.raises(ApprovalRequired):  # require_allowed on a different target needs its own approval
        service.require_allowed(db, req, HIGH, "r2", {})
    assert service.get_approval(db, req, other_id).status == "approved"  # failed attempts did not spend it
    service.consume_approval(db, req, other_id, HIGH, resource="r1", context={})
    db.commit()
    assert service.get_approval(db, req, other_id).status == "consumed"


# ---------------------------------------------------------------- replay

def test_replay_decide_and_consume(client: TestClient, as_user, make_ctx: Make, db: Session) -> None:  # noqa: ANN001
    req, appr = make_ctx(["analyst"]), make_ctx(["operator"])
    aid = _request(client, as_user, req)
    assert _decide(client, as_user, appr, aid).status_code == 200
    for decision in ("approve", "reject"):  # a decided approval can never be re-decided or flipped
        assert _decide(client, as_user, appr, aid, decision).status_code == 409
    assert client.get(f"{U}/approvals/{aid}").json()["status"] == "approved"
    db.info["tenant_id"] = req.tenant_id
    service.consume_approval(db, req, uuid.UUID(aid), HIGH)
    db.commit()  # service callers own the commit; HTTP calls below share the in-memory connection
    with pytest.raises(Conflict):
        service.consume_approval(db, req, uuid.UUID(aid), HIGH)  # replay
    assert _decide(client, as_user, appr, aid).status_code == 409  # cannot resurrect a consumed approval
    with pytest.raises(ApprovalRequired):
        service.require_allowed(db, req, HIGH, "r1")  # a spent approval authorises nothing


def test_rejected_and_pending_approvals_cannot_be_consumed(client: TestClient, as_user, make_ctx: Make, db: Session) -> None:  # noqa: ANN001
    req, appr = make_ctx(["analyst"]), make_ctx(["operator"])
    pending = _request(client, as_user, req, resource="p")
    rejected = _request(client, as_user, req, resource="q")
    assert _decide(client, as_user, appr, rejected, "reject").status_code == 200
    db.info["tenant_id"] = req.tenant_id
    for aid in (pending, rejected):
        with pytest.raises(Conflict):
            service.consume_approval(db, req, uuid.UUID(aid), HIGH)
    with pytest.raises(NotFound):
        service.consume_approval(db, req, uuid.uuid4(), HIGH)
    # a rejection is not a standing permission: re-asking creates a fresh pending approval, never "allow"
    as_user(req)
    d = client.post(f"{U}/evaluate", json={"action": HIGH, "resource": "q"}).json()
    assert d["decision"] == "require_approval" and d["approval_id"] != rejected


# ---------------------------------------------------------------- expiry

def test_expiry_blocks_decide_and_consume(client: TestClient, as_user, make_ctx: Make, db: Session) -> None:  # noqa: ANN001
    req, appr = make_ctx(["analyst"]), make_ctx(["operator"])
    stale_pending = _request(client, as_user, req, resource="a")
    approved = _request(client, as_user, req, resource="b")
    assert _decide(client, as_user, appr, approved).status_code == 200
    now = utcnow()
    set_clock(lambda: now + timedelta(hours=24, minutes=1))
    assert _decide(client, as_user, appr, stale_pending).status_code == 409
    db.info["tenant_id"] = req.tenant_id
    with pytest.raises(Conflict):  # approved-but-expired must not be spendable
        service.consume_approval(db, req, uuid.UUID(approved), HIGH)
    with pytest.raises(ApprovalRequired):
        service.require_allowed(db, req, HIGH, "b")
    assert service.get_approval(db, req, uuid.UUID(approved)).status == "expired"


# ---------------------------------------------------------------- tenant isolation of approvals

def test_cross_tenant_approval_is_invisible(client: TestClient, as_user, make_ctx: Make, tenant_b: uuid.UUID, db: Session) -> None:  # noqa: ANN001
    aid = _request(client, as_user, make_ctx(["analyst"]))
    foreign_approver = make_ctx(["owner"], tenant_id=tenant_b)
    assert _decide(client, as_user, foreign_approver, aid).status_code == 404
    db.info["tenant_id"] = tenant_b
    with pytest.raises(NotFound):
        service.consume_approval(db, foreign_approver, uuid.UUID(aid), HIGH)


# ---------------------------------------------------------------- unknown tool / action denial

def _ev(client: TestClient, action: str, **kw) -> dict:  # noqa: ANN003
    r = client.post(f"{U}/evaluate", json={"action": action, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_unknown_tool_denied_by_default(authed_client: TestClient, db: Session, owner_ctx: AuthContext) -> None:
    c = authed_client
    assert _ev(c, "tool.invoke.never_registered")["decision"] == "deny"
    db.info["tenant_id"] = owner_ctx.tenant_id
    with pytest.raises(PolicyDenied):
        service.require_allowed(db, owner_ctx, "tool.invoke.never_registered")


def test_allow_policy_cannot_open_unregistered_tool(authed_client: TestClient, db: Session, owner_ctx: AuthContext) -> None:
    c = authed_client
    for pattern in ("tool.invoke.ghost", "tool.invoke.*", "tool.*"):
        r = c.post(f"{U}/policies", json={"name": f"open-{pattern}"[:80], "action_pattern": pattern,
                                          "risk_level": "low", "decision": "allow"})
        assert r.status_code in (201, 400, 422), r.text  # a wildcard allow may be refused outright; if stored...
    assert _ev(c, "tool.invoke.ghost")["decision"] == "deny"  # ...it still cannot open an unregistered tool
    db.info["tenant_id"] = owner_ctx.tenant_id
    with pytest.raises(PolicyDenied):
        service.require_allowed(db, owner_ctx, "tool.invoke.ghost")


def test_registered_tool_follows_risk_and_unregister_revokes(authed_client: TestClient, db: Session, owner_ctx: AuthContext) -> None:
    c = authed_client
    db.info["tenant_id"] = owner_ctx.tenant_id
    tool_allowlist.register("calc", RiskLevel.low)
    tool_allowlist.register("shellish", RiskLevel.critical)
    assert _ev(c, "tool.invoke.calc")["decision"] == "allow"
    assert _ev(c, "tool.invoke.shellish")["decision"] == "require_approval"  # high+ never auto-allowed
    tool_allowlist.unregister("calc")
    assert _ev(c, "tool.invoke.calc")["decision"] == "deny"
    with pytest.raises(PolicyDenied):
        service.require_allowed(db, owner_ctx, "tool.invoke.calc")


@pytest.mark.parametrize("action", [
    "tool.invoke.", "tool.invoke.a/b", "tool.invoke.../etc/passwd", "TOOL.INVOKE.CALC",
    "tool.invoke.calc​", "tool.invoke.c a l c", "tool.invoke." + "x" * 300, "tool.invoke.calc;rm -rf /",
    "tool.invoke.*", "tool.invoke.cal?",
])
def test_malformed_or_wildcard_tool_names_never_allowed(authed_client: TestClient, action: str) -> None:
    tool_allowlist.register("calc", RiskLevel.low)
    r = authed_client.post(f"{U}/evaluate", json={"action": action})
    assert r.status_code in (400, 422) or r.json()["decision"] == "deny", (action, r.text)


@pytest.mark.parametrize("action", ["totally.unknown", "code.exec.python", "system.shell.run", "network.external.fetch",
                                    "x", "a.b.c.d.e.f"])
def test_unknown_or_dangerous_actions_never_allow(authed_client: TestClient, action: str) -> None:
    d = _ev(authed_client, action)
    assert d["decision"] in {"deny", "require_approval"}
    assert action != "code.exec.python" or d["decision"] == "deny"
    assert d["decision"] != "allow"


def test_service_level_trailing_newline_is_not_a_registered_tool(db: Session, make_ctx: Make) -> None:
    """Regex `$` accepts a trailing newline; the tool lookup must still not resolve it to the registered tool."""
    ctx = make_ctx(["owner"])
    db.info["tenant_id"] = ctx.tenant_id
    tool_allowlist.register("calc", RiskLevel.low)
    assert service.evaluate(db, ctx, "tool.invoke.calc").decision.value == "allow"
    for action in ("tool.invoke.calc\n", "tool.invoke.calc\r\n", "tool.invoke.calc\x00"):
        assert service.evaluate(db, ctx, action).decision.value == "deny", repr(action)
