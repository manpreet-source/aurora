from __future__ import annotations

import uuid
from collections.abc import Callable

import pytest
from aurora.contracts.common import AuthContext
from aurora.contracts.rbac import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS
from aurora.deps import get_auth_context
from aurora.errors import Forbidden
from aurora.rbac import service
from aurora.rbac.guards import can_grant, ensure_can_grant, require_permission
from aurora.rbac.tenant import assert_same_tenant
from fastapi import FastAPI

P = "/api/v1/rbac"
Ctx = Callable[..., AuthContext]


def test_module_loaded(app: FastAPI, client) -> None:  # noqa: ANN001
    status = app.state.module_status
    entries = status.values() if isinstance(status, dict) else status
    assert any(getattr(m, "name", None) == "rbac" and m.status == "loaded" for m in entries)


def test_permissions_and_builtin_roles(authed_client) -> None:  # noqa: ANN001
    perms = authed_client.get(f"{P}/permissions").json()
    assert {p["key"] for p in perms} == set(PERMISSIONS)
    roles = authed_client.get(f"{P}/roles").json()
    builtin = {r["name"]: r for r in roles if r["builtin"]}
    assert set(builtin) == set(DEFAULT_ROLE_PERMISSIONS)
    assert builtin["owner"]["permissions"] == ["*"] and builtin["owner"]["id"] is None


def test_requires_authentication(client) -> None:  # noqa: ANN001
    assert client.get(f"{P}/roles").status_code == 401


@pytest.mark.parametrize("role", ["viewer", "analyst", "operator"])
def test_denied_without_rbac_permissions(client, as_user, make_ctx: Ctx, role: str) -> None:  # noqa: ANN001
    as_user(make_ctx([role]))
    assert client.get(f"{P}/roles").status_code == (403 if role == "viewer" else 200)  # viewer lacks rbac:read
    r = client.post(f"{P}/roles", json={"name": "x1", "permissions": []})
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"


def test_role_crud_and_validation(authed_client) -> None:  # noqa: ANN001
    c = authed_client
    r = c.post(f"{P}/roles", json={"name": "auditor", "description": "d", "permissions": ["audit:read", "audit:read"]})
    assert r.status_code == 201
    body = r.json()
    assert body["builtin"] is False and body["permissions"] == ["audit:read"]
    rid = body["id"]
    assert c.post(f"{P}/roles", json={"name": "auditor", "permissions": []}).status_code == 409
    assert c.post(f"{P}/roles", json={"name": "owner", "permissions": []}).status_code == 409
    assert c.post(f"{P}/roles", json={"name": "bad", "permissions": ["nope:x"]}).status_code == 422
    assert c.post(f"{P}/roles", json={"name": "wild", "permissions": ["*"]}).status_code == 422
    assert c.post(f"{P}/roles", json={"name": "Bad Name", "permissions": []}).status_code == 422
    u = c.patch(f"{P}/roles/{rid}", json={"permissions": ["audit:read", "users:read"]})
    assert u.status_code == 200 and u.json()["permissions"] == ["audit:read", "users:read"]
    assert any(x["id"] == rid for x in c.get(f"{P}/roles").json())
    assert c.delete(f"{P}/roles/{rid}").status_code == 204
    assert c.delete(f"{P}/roles/{rid}").status_code == 404
    assert c.patch(f"{P}/roles/{uuid.uuid4()}", json={}).status_code == 404


def test_role_tenant_isolation(client, as_user, make_ctx: Ctx, tenant_b: uuid.UUID) -> None:  # noqa: ANN001
    as_user(make_ctx(["owner"]))
    rid = client.post(f"{P}/roles", json={"name": "secret", "permissions": ["audit:read"]}).json()["id"]
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert "secret" not in {r["name"] for r in client.get(f"{P}/roles").json()}
    assert client.patch(f"{P}/roles/{rid}", json={"description": "x"}).status_code == 404
    assert client.delete(f"{P}/roles/{rid}").status_code == 404
    # same name allowed in another tenant
    assert client.post(f"{P}/roles", json={"name": "secret", "permissions": []}).status_code == 201


def test_cannot_grant_permissions_you_lack(client, as_user, make_ctx: Ctx) -> None:  # noqa: ANN001
    caller = make_ctx(permissions={"rbac:manage", "rbac:read", "audit:read"})
    as_user(caller)
    assert client.post(f"{P}/roles", json={"name": "ok", "permissions": ["audit:read"]}).status_code == 201
    r = client.post(f"{P}/roles", json={"name": "esc", "permissions": ["audit:read", "users:manage"]})
    assert r.status_code == 403 and r.json()["error"]["details"]["missing"] == ["users:manage"]


def test_user_roles_get_put(authed_client, add_user, tenant_a) -> None:  # noqa: ANN001
    c = authed_client
    uid = add_user(tenant_a, ["viewer"])
    r = c.get(f"{P}/users/{uid}/roles").json()
    assert r["roles"] == ["viewer"] and "chat:use" not in r["permissions"]
    c.post(f"{P}/roles", json={"name": "chatter", "permissions": ["chat:use"]})
    r = c.put(f"{P}/users/{uid}/roles", json={"roles": ["viewer", "chatter", "chatter"]})
    assert r.status_code == 200
    out = r.json()
    assert out["roles"] == ["viewer", "chatter"] and "chat:use" in out["permissions"]
    assert c.put(f"{P}/users/{uid}/roles", json={"roles": ["ghost"]}).status_code == 422
    assert c.put(f"{P}/users/{uid}/roles", json={"roles": []}).status_code == 422
    assert c.put(f"{P}/users/{uuid.uuid4()}/roles", json={"roles": ["viewer"]}).status_code == 404


def test_user_roles_tenant_isolation(client, as_user, make_ctx: Ctx, add_user, tenant_a, tenant_b) -> None:  # noqa: ANN001
    uid = add_user(tenant_a, ["viewer"])
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert client.get(f"{P}/users/{uid}/roles").status_code == 404
    assert client.put(f"{P}/users/{uid}/roles", json={"roles": ["owner"]}).status_code == 404


def test_last_owner_protected(authed_client, add_user, tenant_a) -> None:  # noqa: ANN001
    c = authed_client
    o1 = add_user(tenant_a, ["owner"])
    r = c.put(f"{P}/users/{o1}/roles", json={"roles": ["viewer"]})
    assert r.status_code == 409
    o2 = add_user(tenant_a, ["owner"])
    assert c.put(f"{P}/users/{o1}/roles", json={"roles": ["viewer"]}).status_code == 200
    assert c.put(f"{P}/users/{o2}/roles", json={"roles": ["viewer"]}).status_code == 409
    # an inactive owner does not count
    add_user(tenant_a, ["owner"], active=False)
    assert c.put(f"{P}/users/{o2}/roles", json={"roles": ["viewer"]}).status_code == 409


def test_no_privilege_escalation_via_assignment(client, as_user, make_ctx: Ctx, add_user, tenant_a) -> None:  # noqa: ANN001
    uid = add_user(tenant_a, ["viewer"])
    victim_owner = add_user(tenant_a, ["owner"])
    add_user(tenant_a, ["owner"])
    as_user(make_ctx(["admin"]))  # admin holds rbac:manage but not '*'
    assert client.put(f"{P}/users/{uid}/roles", json={"roles": ["owner"]}).status_code == 403
    assert client.put(f"{P}/users/{victim_owner}/roles", json={"roles": ["viewer"]}).status_code == 403
    assert client.put(f"{P}/users/{uid}/roles", json={"roles": ["analyst"]}).status_code == 200


def test_delete_role_in_use_conflicts(authed_client, add_user, tenant_a) -> None:  # noqa: ANN001
    c = authed_client
    rid = c.post(f"{P}/roles", json={"name": "temp", "permissions": []}).json()["id"]
    uid = add_user(tenant_a, ["temp"])
    assert c.delete(f"{P}/roles/{rid}").status_code == 409
    c.put(f"{P}/users/{uid}/roles", json={"roles": ["viewer"]})
    assert c.delete(f"{P}/roles/{rid}").status_code == 204


def test_custom_role_permissions_helper(client, db, tenant_a, tenant_b, make_ctx: Ctx) -> None:  # noqa: ANN001
    from aurora.contracts.rbac import RoleCreate
    service.create_role(db, make_ctx(["owner"]), RoleCreate(name="r1", permissions=["chat:use"]))
    service.create_role(db, make_ctx(["owner"], tenant_id=tenant_b), RoleCreate(name="r2", permissions=["audit:read"]))
    assert service.custom_role_permissions(db, tenant_a) == {"r1": frozenset({"chat:use"})}
    assert service.custom_role_permissions(db, tenant_b) == {"r2": frozenset({"audit:read"})}


def test_guard_helpers(make_ctx: Ctx, tenant_a, tenant_b) -> None:
    viewer = make_ctx(["viewer"])
    assert can_grant(make_ctx(["owner"]), ["anything"]) and not can_grant(viewer, ["users:manage"])
    with pytest.raises(Forbidden):
        ensure_can_grant(viewer, ["users:manage"], what="x")
    assert_same_tenant(viewer, tenant_a)
    with pytest.raises(Forbidden) as ei:
        assert_same_tenant(viewer, tenant_b)
    assert ei.value.code == "tenant_mismatch"


def test_require_permission_dependency(client, app: FastAPI, make_ctx: Ctx) -> None:  # noqa: ANN001
    from fastapi import Depends

    @app.get("/_t/guarded")
    def guarded(ctx: AuthContext = Depends(require_permission("tasks:manage"))) -> dict[str, str]:
        return {"ok": "yes"}

    app.dependency_overrides[get_auth_context] = lambda: make_ctx(["analyst"])
    assert client.get("/_t/guarded").status_code == 403
    app.dependency_overrides[get_auth_context] = lambda: make_ctx(["operator"])
    assert client.get("/_t/guarded").status_code == 200
    app.dependency_overrides[get_auth_context] = lambda: make_ctx(permissions=set())
    assert client.get("/_t/guarded").status_code == 403


def test_default_role_sanity() -> None:
    assert DEFAULT_ROLE_PERMISSIONS["viewer"] <= DEFAULT_ROLE_PERMISSIONS["analyst"] <= DEFAULT_ROLE_PERMISSIONS["operator"]
    assert "*" not in {p for r, ps in DEFAULT_ROLE_PERMISSIONS.items() if r != "owner" for p in ps}
