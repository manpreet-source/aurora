"""Privilege escalation, spoofing, tenant crossing, token forgery, role changes taking effect immediately."""

from __future__ import annotations

import jwt
import pytest

from .conftest import PW, P, World

NEW_USER = {"email": "new@example.com", "password": PW, "display_name": "New"}


@pytest.mark.parametrize("role", ["viewer", "analyst", "operator"])
def test_non_admins_cannot_manage_users_or_roles(world: World, role: str) -> None:
    c, h = world.client, world.h[role]
    me = world.ids[role]
    assert c.post(f"{P}/users", headers=h, json=NEW_USER).status_code == 403
    assert c.patch(f"{P}/users/{world.ids['viewer']}", headers=h, json={"is_active": False}).status_code == 403
    assert c.put(f"{P}/rbac/users/{me}/roles", headers=h, json={"roles": ["owner"]}).status_code == 403
    assert c.put(f"{P}/rbac/users/{me}/roles", headers=h, json={"roles": ["admin"]}).status_code == 403
    assert c.post(f"{P}/rbac/roles", headers=h, json={"name": "evil", "permissions": ["security:stop"]}).status_code == 403
    me_perms = c.get(f"{P}/auth/me", headers=h).json()["permissions"]
    assert "*" not in me_perms and "users:manage" not in me_perms and "rbac:manage" not in me_perms


def test_admin_cannot_mint_or_become_owner(world: World) -> None:
    c, adm = world.client, world.h["admin"]
    assert c.put(f"{P}/rbac/users/{world.ids['admin']}/roles", headers=adm, json={"roles": ["owner"]}).status_code == 403
    assert c.put(f"{P}/rbac/users/{world.ids['viewer']}/roles", headers=adm, json={"roles": ["owner"]}).status_code == 403
    assert c.post(f"{P}/users", headers=adm, json={**NEW_USER, "roles": ["owner"]}).status_code == 403
    # '*' cannot be smuggled into a custom role (not in the permission catalogue)
    r = c.post(f"{P}/rbac/roles", headers=adm, json={"name": "godmode", "permissions": ["*"]})
    assert r.status_code in (403, 422)
    # an admin cannot demote or deactivate-then-own an owner either
    assert c.put(f"{P}/rbac/users/{world.ids['owner']}/roles", headers=adm, json={"roles": ["viewer"]}).status_code == 403
    assert c.get(f"{P}/auth/me", headers=world.h["owner"]).json()["permissions"]  # owner unaffected


def test_operator_style_role_cannot_grant_what_it_lacks(world: World) -> None:
    """Admin creates a custom role holding perms the actor has -> allowed; roles/users cannot exceed the grantor."""
    c = world.client
    r = c.post(f"{P}/rbac/roles", headers=world.h["admin"], json={"name": "reader", "permissions": ["chat:use"]})
    assert r.status_code == 201
    # viewer holds no users:manage so cannot assign it, and cannot assign roles at all
    assert c.put(f"{P}/rbac/users/{world.ids['analyst']}/roles", headers=world.h["viewer"],
                 json={"roles": ["reader"]}).status_code == 403


def test_mass_assignment_is_rejected(world: World) -> None:
    c = world.client
    c.cookies.clear()
    r = c.post(f"{P}/auth/register", json={"email": "m@example.com", "password": PW, "display_name": "M",
                                           "tenant_name": "T", "roles": ["owner"], "tenant_id": world.tenant_a})
    assert r.status_code == 422
    c.cookies.clear()
    assert c.patch(f"{P}/users/{world.ids['viewer']}", headers=world.h["owner"],
                   json={"roles": ["owner"]}).status_code == 422
    assert c.patch(f"{P}/users/{world.ids['viewer']}", headers=world.h["owner"],
                   json={"tenant_id": world.tenant_b}).status_code == 422
    assert c.post(f"{P}/users", headers=world.h["owner"],
                  json={**NEW_USER, "tenant_id": world.tenant_b}).status_code == 422


def test_identity_and_tenant_headers_are_ignored(world: World) -> None:
    c = world.client
    spoof = {**world.b_owner, "X-Tenant-Id": world.tenant_a, "X-Tenant": world.tenant_a, "X-User-Id": world.ids["owner"],
             "X-Roles": "owner", "X-Forwarded-User": world.ids["owner"]}
    emails = {u["email"] for u in c.get(f"{P}/users", headers=spoof).json()["items"]}
    assert emails == {"owner-b@example.com"}
    assert c.get(f"{P}/auth/me", headers=spoof).json()["tenant"]["id"] == world.tenant_b
    # viewer + spoofed role header still a viewer
    assert c.get(f"{P}/users", headers={**world.h["viewer"], "X-Roles": "owner"}).status_code == 403


def test_cross_tenant_user_and_role_access_is_404(world: World) -> None:
    c, b = world.client, world.b_owner
    uid = world.ids["viewer"]
    assert c.get(f"{P}/users/{uid}", headers=b).status_code == 404
    assert c.patch(f"{P}/users/{uid}", headers=b, json={"is_active": False}).status_code == 404
    assert c.get(f"{P}/rbac/users/{uid}/roles", headers=b).status_code == 404
    assert c.put(f"{P}/rbac/users/{uid}/roles", headers=b, json={"roles": ["viewer"]}).status_code == 404
    assert c.get(f"{P}/auth/me", headers=world.h["viewer"]).json()["user"]["is_active"] is True


def test_token_claims_cannot_elevate(world: World, app) -> None:  # noqa: ANN001
    """A validly signed token carrying extra role/permission/tenant claims gets no extra power."""
    c, s = world.client, app.state.settings
    tok = world.h["viewer"]["Authorization"].split()[1]
    claims = jwt.decode(tok, s.secret_key, algorithms=["HS256"])
    for extra in ({"roles": ["owner"]}, {"permissions": ["*"]}, {"role": "owner", "is_admin": True},
                  {"tid": world.tenant_b}):
        forged = jwt.encode({**claims, **extra}, s.secret_key, algorithm="HS256")
        h = {"Authorization": f"Bearer {forged}"}
        assert c.post(f"{P}/security/stop", headers=h, json={"reason": "forged claims"}).status_code in (401, 403)
        assert c.get(f"{P}/users", headers=h).status_code in (401, 403)
    # swapping the subject to another tenant's user under tenant A's tid must not authenticate
    swapped = jwt.encode({**claims, "sub": world.b_owner_id}, s.secret_key, algorithm="HS256")
    assert c.get(f"{P}/users", headers={"Authorization": f"Bearer {swapped}"}).status_code in (401, 403)


def test_role_change_applies_to_live_tokens_immediately(world: World) -> None:
    c, op = world.client, world.h["operator"]
    assert c.post(f"{P}/security/stop", headers=op, json={"reason": "before demotion"}).status_code == 200
    assert c.post(f"{P}/security/stop/release", headers=op).status_code == 200
    r = c.put(f"{P}/rbac/users/{world.ids['operator']}/roles", headers=world.h["owner"], json={"roles": ["viewer"]})
    assert r.status_code == 200
    assert c.post(f"{P}/security/stop", headers=op, json={"reason": "after demotion"}).status_code == 403
    assert c.post(f"{P}/security/stop/release", headers=op).status_code == 403


def test_deactivated_user_token_dies_immediately(world: World) -> None:
    c = world.client
    assert c.get(f"{P}/auth/me", headers=world.h["analyst"]).status_code == 200
    assert c.patch(f"{P}/users/{world.ids['analyst']}", headers=world.h["owner"], json={"is_active": False}).status_code == 200
    assert c.get(f"{P}/auth/me", headers=world.h["analyst"]).status_code == 401
    assert c.post(f"{P}/auth/login", json={"email": "analyst-a@example.com", "password": PW}).status_code in (401, 403)


def test_last_owner_cannot_be_removed(world: World) -> None:
    c, o = world.client, world.h["owner"]
    assert c.put(f"{P}/rbac/users/{world.ids['owner']}/roles", headers=o, json={"roles": ["admin"]}).status_code in (403, 409)
    assert "owner" in c.get(f"{P}/rbac/users/{world.ids['owner']}/roles", headers=o).json()["roles"]


def test_csrf_protects_cookie_sessions_on_stop(world: World) -> None:
    """Cookie-authenticated unsafe requests without the double-submit token are refused and have no effect."""
    c = world.client
    r = c.post(f"{P}/auth/login", json={"email": "operator-a@example.com", "password": PW})
    assert r.status_code == 200
    body = {"reason": "csrf probe"}
    assert c.post(f"{P}/security/stop", json=body).status_code == 403
    assert c.post(f"{P}/security/stop", json=body, headers={"X-CSRF-Token": "forged"}).status_code == 403
    assert c.get(f"{P}/security/stop", headers=world.h["owner"]).json()["active"] is False
    assert c.post(f"{P}/security/stop", json=body, headers={"X-CSRF-Token": r.json()["csrf_token"]}).status_code == 200
    c.cookies.clear()


def test_password_change_requires_current_password(world: World) -> None:
    c = world.client
    r = c.post(f"{P}/auth/password", headers=world.h["viewer"],
               json={"current_password": "wrong-password-xx", "new_password": "another-long-password-1"})
    assert r.status_code in (400, 401, 403)
    assert c.post(f"{P}/auth/login", json={"email": "viewer-a@example.com", "password": PW}).status_code == 200
    c.cookies.clear()
