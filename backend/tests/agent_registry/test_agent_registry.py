from __future__ import annotations

import uuid

import pytest
from aurora.agent_registry import service
from aurora.agent_registry.models import AgentVersion, AgentVersionImmutableError
from aurora.agent_registry.templates import TEMPLATES, validate_templates
from aurora.contracts.agent_registry import AGENT_SCOPES, AgentCreate
from sqlalchemy import select

B = "/api/v1/agents"


def body(key: str = "alpha", **kw):  # noqa: ANN003, ANN201
    d = {"key": key, "name": key.title(), "scopes": ["model.complete"]}
    d.update(kw)
    return d


def mk(c, key: str = "alpha", **kw):  # noqa: ANN001, ANN003, ANN201
    r = c.post(B, json=body(key, **kw))
    assert r.status_code == 201, r.text
    return r.json()


def test_module_loaded(app) -> None:  # noqa: ANN001
    assert {m.name: m.status for m in app.state.module_status}["agent_registry"] == "loaded"


def test_templates_valid() -> None:
    assert validate_templates() == []
    assert all(set(t.scopes) <= set(AGENT_SCOPES) for t in TEMPLATES)


def test_create_get_list_and_identity(authed_client) -> None:  # noqa: ANN001
    a, b = mk(authed_client, "alpha"), mk(authed_client, "beta")
    assert a["status"] == "draft" and a["version"] == 1 and a["identity_id"] != b["identity_id"]
    assert authed_client.get(f"{B}/{a['id']}").json()["key"] == "alpha"
    page = authed_client.get(B, params={"limit": 1}).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    page2 = authed_client.get(B, params={"limit": 1, "cursor": page["next_cursor"]}).json()
    assert page2["items"][0]["id"] != page["items"][0]["id"]
    assert [x["key"] for x in authed_client.get(B, params={"q": "bet"}).json()["items"]] == ["beta"]
    assert authed_client.get(B, params={"status": "enabled"}).json()["items"] == []
    assert authed_client.get(B, params={"status": "bogus"}).status_code == 422


def test_duplicate_key_and_bad_input(authed_client) -> None:  # noqa: ANN001
    mk(authed_client, "alpha")
    assert authed_client.post(B, json=body("alpha")).status_code == 422
    assert authed_client.post(B, json=body("Bad-Key")).status_code == 422
    assert authed_client.post(B, json=body("zed", scopes=["root.everything"])).status_code == 422
    assert authed_client.post(B, json=body("zed", template_key="nope")).status_code == 422


def test_scope_rules(authed_client) -> None:  # noqa: ANN001
    assert authed_client.post(B, json=body("t1", tool_allowlist=["calculator"])).status_code == 422
    assert authed_client.post(B, json=body("t2", collaboration={"may_delegate_to": ["x"]})).status_code == 422
    assert authed_client.post(B, json=body("t3", collaboration={"may_receive_from": ["t3"]})).status_code == 422
    ok = mk(authed_client, "t4", scopes=["tools.execute", "model.complete"], tool_allowlist=["calculator"])
    assert ok["scopes"] == ["model.complete", "tools.execute"]


def test_validate_dry_run(authed_client) -> None:  # noqa: ANN001
    r = authed_client.post(f"{B}/validate", json=body("v1", scopes=["sandbox.run"])).json()
    assert r["valid"] and any("sandbox.run" in w for w in r["warnings"])
    mk(authed_client, "v1")
    assert authed_client.post(f"{B}/validate", json=body("v1")).json()["valid"] is False
    assert authed_client.get(B).json()["items"][0]["key"] == "v1" and len(authed_client.get(B).json()["items"]) == 1


def test_templates_and_instantiate_not_inherited(authed_client) -> None:  # noqa: ANN001
    ts = authed_client.get(f"{B}/templates").json()
    assert {t["key"] for t in ts} >= {"coordinator", "code_helper"}
    r = authed_client.post(f"{B}/templates/code_helper/instantiate", json={"key": "coder"})
    assert r.status_code == 201 and r.json()["template_key"] == "code_helper"
    assert r.json()["scopes"] == ["memory.read", "model.complete", "sandbox.run"]
    # editing the instance does not touch the template; extending scopes beyond template is explicit
    authed_client.patch(f"{B}/{r.json()['id']}", json={"scopes": ["model.complete"]})
    tpl = next(t for t in authed_client.get(f"{B}/templates").json() if t["key"] == "code_helper")
    assert "sandbox.run" in tpl["scopes"]
    assert authed_client.post(f"{B}/templates/zzz/instantiate", json={"key": "q1"}).status_code == 404
    w = authed_client.post(f"{B}/validate", json=body("c2", template_key="reviewer", scopes=["sandbox.run"])).json()
    assert any("broader than template" in x for x in w["warnings"])


def test_versions_immutable(authed_client, db) -> None:  # noqa: ANN001
    a = mk(authed_client)
    r = authed_client.patch(f"{B}/{a['id']}", json={"name": "New", "scopes": ["memory.read"], "change_note": "n"})
    assert r.json()["version"] == 2 and r.json()["scopes"] == ["memory.read"]
    vs = authed_client.get(f"{B}/{a['id']}/versions").json()
    assert [v["version"] for v in vs] == [2, 1]
    assert vs[1]["snapshot"]["scopes"] == ["model.complete"] and vs[0]["change_note"] == "n"
    row = db.execute(select(AgentVersion).where(AgentVersion.agent_id == uuid.UUID(a["id"]))).scalars().first()
    row.change_note = "tamper"
    with pytest.raises(AgentVersionImmutableError):
        db.flush()
    db.rollback()
    assert authed_client.patch(f"{B}/{a['id']}", json={}).status_code == 422
    assert authed_client.patch(f"{B}/{a['id']}", json={"scopes": ["x"]}).status_code == 422


def test_enable_disable_retire(authed_client) -> None:  # noqa: ANN001
    a = mk(authed_client)
    assert authed_client.post(f"{B}/{a['id']}/enable").json()["status"] == "enabled"
    assert authed_client.post(f"{B}/{a['id']}/disable").json()["status"] == "disabled"
    assert authed_client.delete(f"{B}/{a['id']}").status_code == 204
    assert authed_client.get(f"{B}/{a['id']}").json()["status"] == "retired"
    assert authed_client.post(f"{B}/{a['id']}/enable").status_code == 409
    assert authed_client.patch(f"{B}/{a['id']}", json={"name": "x"}).status_code == 409
    assert authed_client.post(B, json=body("alpha")).status_code == 422  # key never reused


def test_cycle_rejected_on_enable_and_edit(authed_client) -> None:  # noqa: ANN001
    d = {"scopes": ["delegate"]}
    a = mk(authed_client, "aa", **d, collaboration={"may_delegate_to": ["bb"]})
    b = mk(authed_client, "bb", **d, collaboration={"may_delegate_to": ["cc"]})
    c = mk(authed_client, "cc", **d, collaboration={"may_delegate_to": ["aa"]})
    for x in (a, b):
        assert authed_client.post(f"{B}/{x['id']}/enable").status_code == 200
    r = authed_client.post(f"{B}/{c['id']}/enable")
    assert r.status_code == 409 and r.json()["error"]["code"] == "delegation_cycle"
    assert r.json()["error"]["details"]["cycles"] == [["aa", "bb", "cc"]]
    assert authed_client.get(f"{B}/{c['id']}").json()["status"] == "draft"
    # no cycle when c does not point back; then editing it to point back is rejected
    authed_client.patch(f"{B}/{c['id']}", json={"collaboration": {"may_delegate_to": []}})
    assert authed_client.post(f"{B}/{c['id']}/enable").status_code == 200
    r = authed_client.patch(f"{B}/{c['id']}", json={"collaboration": {"may_delegate_to": ["aa"]}})
    assert r.status_code == 409
    rules = authed_client.get(f"{B}/collaboration-rules").json()
    assert rules["cycles"] == [] and sorted(rules["rules"]) == ["aa", "bb", "cc"]
    assert ["aa", "bb"] in rules["delegation_edges"]


def test_find_cycles_unit() -> None:
    assert service.find_cycles({"a": ["b"], "b": ["a"], "c": ["c"]}) == [["a", "b"], ["c"]]
    assert service.find_cycles({"a": ["b"], "b": []}) == []


def test_rbac(client, as_user, make_ctx) -> None:  # noqa: ANN001
    as_user(make_ctx(permissions={"agents:read"}))
    assert client.get(B).status_code == 200
    assert client.get(f"{B}/templates").status_code == 200
    assert client.post(B, json=body()).status_code == 403
    assert client.post(f"{B}/validate", json=body()).status_code == 403
    assert client.post(f"{B}/templates/reviewer/instantiate", json={"key": "rv"}).status_code == 403
    as_user(make_ctx(permissions={"agents:manage"}))
    assert client.get(B).status_code == 403
    a = client.post(B, json=body()).json()
    for m, p in (("post", "enable"), ("post", "disable")):
        assert getattr(client, m)(f"{B}/{a['id']}/{p}").status_code == 200
    assert client.patch(f"{B}/{a['id']}", json={"name": "z"}).status_code == 200
    assert client.delete(f"{B}/{a['id']}").status_code == 204


def test_unauthenticated(client) -> None:  # noqa: ANN001
    assert client.get(B).status_code == 401


def test_tenant_isolation(client, as_user, make_ctx, tenant_b) -> None:  # noqa: ANN001
    as_user(make_ctx())
    a = mk(client, "alpha")
    as_user(make_ctx(tenant_id=tenant_b))
    assert client.get(f"{B}/{a['id']}").status_code == 404
    assert client.post(f"{B}/{a['id']}/enable").status_code == 404
    assert client.delete(f"{B}/{a['id']}").status_code == 404
    assert client.get(f"{B}/{a['id']}/versions").status_code == 404
    assert client.get(B).json()["items"] == []
    b = mk(client, "alpha")  # same key allowed in another tenant
    assert b["id"] != a["id"] and b["identity_id"] != a["identity_id"]
    assert client.get(f"{B}/collaboration-rules").json()["rules"] == {}


def test_idempotency(authed_client) -> None:  # noqa: ANN001
    h = {"Idempotency-Key": "k-1"}
    r1 = authed_client.post(B, json=body("idem"), headers=h)
    r2 = authed_client.post(B, json=body("idem"), headers=h)
    assert r1.status_code == r2.status_code == 201 and r1.json()["id"] == r2.json()["id"]


def test_audit_events(authed_client, db, tenant_a) -> None:  # noqa: ANN001
    a = mk(authed_client)
    authed_client.patch(f"{B}/{a['id']}", json={"name": "N"})
    authed_client.post(f"{B}/{a['id']}/enable")
    authed_client.post(f"{B}/{a['id']}/disable")
    authed_client.delete(f"{B}/{a['id']}")
    authed_client.post(f"{B}/templates/reviewer/instantiate", json={"key": "rv"})
    from aurora.audit.models import AuditEvent
    acts = {e.action for e in db.execute(select(AuditEvent).where(AuditEvent.tenant_id == tenant_a)).scalars()}
    assert {"agents.create", "agents.update", "agents.enable", "agents.disable", "agents.retire",
            "agents.instantiate"} <= acts


def test_service_builtin_and_lookup(db, make_ctx) -> None:  # noqa: ANN001
    ctx = make_ctx()
    out = service.create_agent(db, ctx, AgentCreate(key="seeded", name="S", scopes=["memory.read"]), builtin=True)
    assert out.builtin and service.get_by_key(db, ctx.tenant_id, "seeded").id == out.id
    assert service.get_by_key(db, ctx.tenant_id, "none") is None
