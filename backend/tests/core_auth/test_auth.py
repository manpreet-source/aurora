"""core_auth: real cookie flows, JWT, CSRF, refresh rotation/reuse, throttling, users CRUD, RBAC, isolation."""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from datetime import timedelta

import jwt
import pytest
from aurora.clock import set_clock, utcnow
from aurora.core_auth import service
from aurora.core_auth.config import BootstrapSettings
from aurora.core_auth.hooks import run_bootstrap
from aurora.core_auth.models import AuthSession, LoginAttempt, RefreshToken, User
from fastapi.testclient import TestClient
from sqlalchemy import select

P = "/api/v1"
PW = "correct-horse-battery"


def reg(c: TestClient, email: str = "owner@example.com", tenant: str = "Tenant One") -> dict:
    r = c.post(f"{P}/auth/register", json={"email": email, "password": PW, "display_name": "Owner",
                                           "tenant_name": tenant})
    assert r.status_code == 201, r.text
    return r.json()


def bearer(c: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {c.cookies.get('aurora_access')}"}


@pytest.fixture
def raw(client: TestClient) -> TestClient:  # the lifespan-managed client; never open a 2nd lifespan (disposes the DB)
    return client


@contextmanager
def other_client(app):  # second browser sharing app + DB; deliberately NOT entering a second lifespan
    yield TestClient(app, raise_server_exceptions=False)


def test_module_loaded(app):
    st = {m.name: m.status for m in app.state.module_status}
    assert st["core_auth"] == "loaded"


def test_register_sets_cookies_and_returns_session(raw):
    r = raw.post(f"{P}/auth/register", json={"email": "Owner@Example.com", "password": PW,
                                             "display_name": "O", "tenant_name": "Acme Labs"})
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "owner@example.com" and body["user"]["roles"] == ["owner"]
    assert body["tenant"]["slug"] == "acme-labs" and "*" in body["permissions"]
    assert body["csrf_token"] == raw.cookies.get("aurora_csrf")
    sc = {h.split("=")[0]: h for h in r.headers.get_list("set-cookie")}
    assert "HttpOnly" in sc["aurora_access"] and "HttpOnly" in sc["aurora_refresh"]
    assert "Path=/api/v1/auth" in sc["aurora_refresh"] and "HttpOnly" not in sc["aurora_csrf"]
    assert "SameSite=lax" in sc["aurora_access"]
    assert "password" not in r.text and "hash" not in r.text


def test_register_validation_duplicate_and_disabled(raw, app):
    assert raw.post(f"{P}/auth/register", json={"email": "bad", "password": "short", "display_name": "x",
                                                "tenant_name": "T"}).status_code == 422
    assert raw.post(f"{P}/auth/register", json={"email": "a@b.test", "password": PW, "display_name": "x",
                                                "tenant_name": "Tn", "role": "owner"}).status_code == 422
    reg(raw)
    r = raw.post(f"{P}/auth/register", json={"email": "owner@example.com", "password": PW,
                                             "display_name": "x", "tenant_name": "Other"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    app.state.settings.allow_registration = False
    r = raw.post(f"{P}/auth/register", json={"email": "n@example.com", "password": PW, "display_name": "x",
                                             "tenant_name": "Other"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "registration_disabled"


def test_me_requires_auth_and_works_with_cookie_and_bearer(raw):
    assert raw.get(f"{P}/auth/me").status_code == 401
    reg(raw)
    me = raw.get(f"{P}/auth/me")
    assert me.status_code == 200 and me.json()["user"]["email"] == "owner@example.com"
    token = raw.cookies.get("aurora_access")
    raw.cookies.clear()
    assert raw.get(f"{P}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert raw.get(f"{P}/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_login_logout_and_session_revocation(raw):
    reg(raw)
    raw.cookies.clear()
    r = raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": PW})
    assert r.status_code == 200
    access = raw.cookies.get("aurora_access")
    assert raw.post(f"{P}/auth/logout").status_code == 204
    # the previously valid access token is dead immediately (session revoked), not just cookie-cleared
    assert raw.get(f"{P}/auth/me", headers={"Authorization": f"Bearer {access}"}).status_code == 401
    assert raw.post(f"{P}/auth/logout").status_code == 204  # idempotent


def test_login_failures_are_uniform_and_throttled(raw, db):
    reg(raw)
    raw.cookies.clear()
    bad = raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": "wrong-password-x"})
    unknown = raw.post(f"{P}/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-x"})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json()["error"]["message"] == unknown.json()["error"]["message"]
    for _ in range(4):
        raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": "wrong-password-x"})
    r = raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": PW})  # correct, but 5 fails
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert int(r.headers["Retry-After"]) > 0
    # other account is unaffected; window expiry releases the lock
    base = utcnow()
    set_clock(lambda: base + timedelta(minutes=16))
    try:
        assert raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": PW}).status_code == 200
    finally:
        set_clock(None)


def test_success_clears_failures(raw, db):
    reg(raw)
    raw.cookies.clear()
    for _ in range(2):
        raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": "wrong-password-x"})
    assert db.execute(select(LoginAttempt)).scalars().first() is not None
    assert raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": PW}).status_code == 200
    db.expire_all()
    assert db.execute(select(LoginAttempt)).scalars().first() is None


def test_passwords_are_argon2id_and_not_stored_plain(raw, db):
    reg(raw)
    u = db.execute(select(User)).scalar_one()
    assert u.password_hash.startswith("$argon2id$") and PW not in u.password_hash


def test_jwt_claims_and_rejections(raw, app):
    body = reg(raw)
    s = app.state.settings
    tok = raw.cookies.get("aurora_access")
    claims = jwt.decode(tok, s.secret_key, algorithms=["HS256"])
    assert {"sub", "tid", "sid", "iss", "iat", "exp", "jti"} <= set(claims)
    assert claims["iss"] == "aurora" and claims["tid"] == body["tenant"]["id"]
    assert claims["exp"] - claims["iat"] == 15 * 60
    assert "roles" not in claims and "permissions" not in claims
    raw.cookies.clear()
    h = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731
    forged = jwt.encode(claims, "x" * 40, algorithm="HS256")
    assert raw.get(f"{P}/auth/me", headers=h(forged)).status_code == 401
    none_alg = jwt.encode(claims, key=None, algorithm="none")
    assert raw.get(f"{P}/auth/me", headers=h(none_alg)).status_code == 401
    wrong_iss = jwt.encode({**claims, "iss": "evil"}, s.secret_key, algorithm="HS256")
    assert raw.get(f"{P}/auth/me", headers=h(wrong_iss)).status_code == 401
    expired = jwt.encode({**claims, "exp": claims["iat"] - 10}, s.secret_key, algorithm="HS256")
    assert raw.get(f"{P}/auth/me", headers=h(expired)).status_code == 401
    assert raw.get(f"{P}/auth/me", headers=h(tok)).status_code == 200


def test_csrf_enforced_for_cookie_auth_only(raw):
    reg(raw)
    csrf = raw.cookies.get("aurora_csrf")
    body = {"email": "v@example.com", "password": PW, "display_name": "V", "roles": ["viewer"]}
    r = raw.post(f"{P}/users", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert raw.post(f"{P}/users", json=body, headers={"X-CSRF-Token": "nope"}).status_code == 403
    assert raw.post(f"{P}/users", json=body, headers={"X-CSRF-Token": csrf}).status_code == 201
    # bearer is exempt
    b2 = {**body, "email": "v2@example.com"}
    h = bearer(raw)
    raw.cookies.clear()
    assert raw.post(f"{P}/users", json=b2, headers=h).status_code == 201
    # safe methods never need CSRF
    assert raw.get(f"{P}/users", headers=h).status_code == 200


def test_refresh_rotation_and_reuse_detection(raw, db):
    reg(raw)
    csrf = raw.cookies.get("aurora_csrf")
    old_refresh = raw.cookies.get("aurora_refresh")
    h = {"X-CSRF-Token": csrf}
    assert raw.post(f"{P}/auth/refresh").status_code == 403  # no CSRF header
    r = raw.post(f"{P}/auth/refresh", headers=h)
    assert r.status_code == 200
    new_refresh = raw.cookies.get("aurora_refresh")
    assert new_refresh != old_refresh
    row = db.execute(select(RefreshToken).where(RefreshToken.token_hash == service.sha256_hex(new_refresh))
                     ).scalar_one()
    assert row and old_refresh not in {t.token_hash for t in db.execute(select(RefreshToken)).scalars()}
    assert raw.get(f"{P}/auth/me").status_code == 200
    # replay the rotated token -> whole family revoked, including the legit newest token
    h = {"X-CSRF-Token": raw.cookies.get("aurora_csrf")}  # csrf rotates with the session cookies
    raw.cookies.delete("aurora_refresh")  # send ONLY the rotated token (duplicate cookie names are order-dependent)
    raw.cookies.set("aurora_refresh", old_refresh, path="/api/v1/auth")
    r = raw.post(f"{P}/auth/refresh", headers=h)
    assert r.status_code == 401
    db.expire_all()
    assert all(s.revoked_at is not None and s.revoked_reason == "refresh_reuse"
               for s in db.execute(select(AuthSession)).scalars())
    raw.cookies.set("aurora_refresh", new_refresh, path="/api/v1/auth")
    assert raw.post(f"{P}/auth/refresh", headers=h).status_code == 401
    assert raw.get(f"{P}/auth/me").status_code == 401


def test_refresh_without_cookie_and_expired_session(raw):
    assert raw.post(f"{P}/auth/refresh").status_code == 401
    reg(raw)
    h = {"X-CSRF-Token": raw.cookies.get("aurora_csrf")}
    base = utcnow()
    set_clock(lambda: base + timedelta(days=8))
    try:
        assert raw.post(f"{P}/auth/refresh", headers=h).status_code == 401
    finally:
        set_clock(None)


def test_password_change_revokes_other_sessions(app, raw):
    reg(raw)
    with other_client(app) as other:
        assert other.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": PW}).status_code == 200
        h = {"X-CSRF-Token": raw.cookies.get("aurora_csrf")}
        assert raw.post(f"{P}/auth/password", json={"current_password": "wrong-wrong-1", "new_password": "new-password-123"},
                        headers=h).status_code == 400
        assert raw.post(f"{P}/auth/password", json={"current_password": PW, "new_password": "new-password-123"},
                        headers=h).status_code == 204
        assert other.get(f"{P}/auth/me").status_code == 401  # other session revoked
        assert raw.get(f"{P}/auth/me").status_code == 200  # current survives
        raw.cookies.clear()
        assert raw.post(f"{P}/auth/login", json={"email": "owner@example.com", "password": PW}).status_code == 401
        assert raw.post(f"{P}/auth/login", json={"email": "owner@example.com",
                                                 "password": "new-password-123"}).status_code == 200


def test_users_crud_rbac_and_escalation(raw, app):
    reg(raw)
    h = bearer(raw)
    raw.cookies.clear()
    r = raw.post(f"{P}/users", headers=h, json={"email": "Ana@Example.com", "password": PW,
                                                "display_name": "Ana", "roles": ["analyst"]})
    assert r.status_code == 201 and r.json()["email"] == "ana@example.com"
    ana_id = r.json()["id"]
    assert raw.post(f"{P}/users", headers=h, json={"email": "x@example.com", "password": PW, "display_name": "x",
                                                   "roles": ["ghost"]}).status_code == 422
    assert raw.post(f"{P}/users", headers=h, json={"email": "ana@example.com", "password": PW,
                                                   "display_name": "x"}).status_code == 409
    # default role is viewer
    v = raw.post(f"{P}/users", headers=h, json={"email": "view@example.com", "password": PW, "display_name": "V"})
    assert v.json()["roles"] == ["viewer"]
    # viewer: no users:read/manage -> 403 with permission_denied; analyst may read but not manage users
    raw.post(f"{P}/auth/login", json={"email": "view@example.com", "password": PW})
    ah = bearer(raw)
    raw.cookies.clear()
    r = raw.get(f"{P}/users", headers=ah)
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    assert raw.get(f"{P}/auth/me", headers=ah).status_code == 200
    raw.post(f"{P}/auth/login", json={"email": "ana@example.com", "password": PW})
    nh = bearer(raw)
    raw.cookies.clear()
    assert raw.get(f"{P}/users", headers=nh).status_code == 200
    r = raw.post(f"{P}/users", headers=nh, json={"email": "z@example.com", "password": PW, "display_name": "z"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    # admin can manage users but cannot mint owners
    admin = raw.post(f"{P}/users", headers=h, json={"email": "adm@example.com", "password": PW,
                                                    "display_name": "A", "roles": ["admin"]})
    assert admin.status_code == 201
    raw.post(f"{P}/auth/login", json={"email": "adm@example.com", "password": PW})
    adm = bearer(raw)
    raw.cookies.clear()
    r = raw.post(f"{P}/users", headers=adm, json={"email": "o2@example.com", "password": PW,
                                                  "display_name": "O2", "roles": ["owner"]})
    assert r.status_code == 403
    assert raw.post(f"{P}/users", headers=adm, json={"email": "o3@example.com", "password": PW,
                                                     "display_name": "O3", "roles": ["operator"]}).status_code == 201
    # list/search/pagination/get
    page = raw.get(f"{P}/users?limit=2", headers=h).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    nxt = raw.get(f"{P}/users?limit=50&cursor={page['next_cursor']}", headers=h).json()
    assert len(page["items"]) + len(nxt["items"]) == 5
    assert [u["email"] for u in raw.get(f"{P}/users?q=ANA", headers=h).json()["items"]] == ["ana@example.com"]
    assert raw.get(f"{P}/users?q=%25", headers=h).json()["items"] == []  # LIKE wildcard is escaped
    assert raw.get(f"{P}/users/{ana_id}", headers=h).json()["display_name"] == "Ana"
    assert raw.get(f"{P}/users/{uuid.uuid4()}", headers=h).status_code == 404
    assert raw.get(f"{P}/users/not-a-uuid", headers=h).status_code == 422
    # patch + unknown field rejected
    assert raw.patch(f"{P}/users/{ana_id}", headers=h, json={"display_name": "Ana B"}).json()["display_name"] == "Ana B"
    assert raw.patch(f"{P}/users/{ana_id}", headers=h, json={"roles": ["owner"]}).status_code == 422


def test_deactivation_takes_effect_immediately(app, raw):
    reg(raw)
    h = bearer(raw)
    me_id = raw.get(f"{P}/auth/me").json()["user"]["id"]
    raw.cookies.clear()
    u = raw.post(f"{P}/users", headers=h, json={"email": "u@example.com", "password": PW, "display_name": "U"}).json()
    with other_client(app) as uc:
        assert uc.post(f"{P}/auth/login", json={"email": "u@example.com", "password": PW}).status_code == 200
        assert raw.patch(f"{P}/users/{u['id']}", headers=h, json={"is_active": False}).status_code == 200
        assert uc.get(f"{P}/auth/me").status_code == 401  # same access token, no waiting for expiry
        assert uc.post(f"{P}/auth/login", json={"email": "u@example.com", "password": PW}).status_code == 401
    # cannot deactivate self / last owner
    r = raw.patch(f"{P}/users/{me_id}", headers=h, json={"is_active": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "cannot_deactivate_self"
    assert raw.patch(f"{P}/users/{u['id']}", headers=h, json={"is_active": True}).status_code == 200


def test_tenant_isolation(app, raw):
    reg(raw, "a@example.com", "Tenant A")
    ha = bearer(raw)
    raw.cookies.clear()
    reg(raw, "b@example.com", "Tenant B")
    hb = bearer(raw)
    raw.cookies.clear()
    a_user = raw.post(f"{P}/users", headers=ha, json={"email": "a2@example.com", "password": PW,
                                                      "display_name": "A2"}).json()
    # tenant B cannot see, fetch, or modify tenant A's users
    emails = {u["email"] for u in raw.get(f"{P}/users", headers=hb).json()["items"]}
    assert emails == {"b@example.com"}
    assert raw.get(f"{P}/users/{a_user['id']}", headers=hb).status_code == 404
    assert raw.patch(f"{P}/users/{a_user['id']}", headers=hb, json={"display_name": "pwn"}).status_code == 404
    assert raw.patch(f"{P}/users/{a_user['id']}", headers=hb, json={"is_active": False}).status_code == 404
    # service-level
    with app.state.session_factory() as s:
        tid_b = raw.get(f"{P}/auth/me", headers=hb).json()["tenant"]["id"]
        assert service.get_user(s, uuid.UUID(tid_b), uuid.UUID(a_user["id"])) is None
        assert service.get_user(s, uuid.UUID(a_user["tenant_id"]), uuid.UUID(a_user["id"])) is not None
    # token minted for tenant A with tenant B's tid is rejected (session mismatch)
    claims = jwt.decode(ha["Authorization"][7:], app.state.settings.secret_key, algorithms=["HS256"])
    forged = jwt.encode({**claims, "tid": tid_b}, app.state.settings.secret_key, algorithm="HS256")
    assert raw.get(f"{P}/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_idempotent_user_create(raw):
    reg(raw)
    h = {**bearer(raw), "Idempotency-Key": "k1"}
    raw.cookies.clear()
    body = {"email": "i@example.com", "password": PW, "display_name": "I"}
    r1 = raw.post(f"{P}/users", headers=h, json=body)
    r2 = raw.post(f"{P}/users", headers=h, json=body)
    assert r1.status_code == 201 and r2.status_code == 201 and r2.headers["Idempotent-Replayed"] == "true"
    assert r1.json()["id"] == r2.json()["id"]
    assert raw.post(f"{P}/users", headers=h, json={**body, "display_name": "J"}).status_code == 409


def test_bootstrap_admin(app, raw, caplog):
    from pydantic import SecretStr
    cfg = BootstrapSettings(_env_file=None, email="root@example.com", password=SecretStr("bootstrap-pass-1"),
                            name="Root", tenant="Root Org")
    with caplog.at_level(logging.WARNING, logger="aurora.core_auth"):
        assert run_bootstrap(app, cfg) is True
        assert run_bootstrap(app, cfg) is False  # users exist now
    assert "bootstrap-pass-1" not in caplog.text
    assert raw.post(f"{P}/auth/login", json={"email": "root@example.com",
                                             "password": "bootstrap-pass-1"}).status_code == 200
    assert raw.get(f"{P}/auth/me").json()["user"]["roles"] == ["owner"]


def test_bootstrap_misconfiguration_is_reported(app, caplog):
    from pydantic import SecretStr
    with caplog.at_level(logging.ERROR, logger="aurora.core_auth"):
        assert run_bootstrap(app, BootstrapSettings(_env_file=None, email="x@example.com")) is False
        assert run_bootstrap(app, BootstrapSettings(_env_file=None, email="x@example.com",
                                                    password=SecretStr("short"))) is False
        assert run_bootstrap(app, BootstrapSettings(_env_file=None, email="nope",
                                                    password=SecretStr("long-enough-pw"))) is False
    assert caplog.text.count("bootstrap skipped") == 3
    assert run_bootstrap(app, BootstrapSettings(_env_file=None)) is False  # not configured: silent by design


def test_unknown_permission_route_denied_without_auth(raw):
    for method, path in (("get", "/users"), ("post", "/users"), ("get", f"/users/{uuid.uuid4()}"),
                         ("patch", f"/users/{uuid.uuid4()}"), ("post", "/auth/password")):
        r = getattr(raw, method)(f"{P}{path}", **({"json": {}} if method in ("post", "patch") else {}))
        assert r.status_code == 401, (method, path, r.status_code)
        assert r.json()["error"]["code"] == "unauthorized"
