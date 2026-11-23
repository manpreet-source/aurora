"""auth_ext: TOTP MFA, recovery codes, password reset, session review/revocation, lockout review.

Notification delivery uses a local stub sink registered in the service registry (no real email exists)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import timedelta

import pyotp
import pytest
from aurora import registry
from aurora.clock import set_clock, utcnow
from aurora.contracts.protocols import SERVICE_NOTIFICATIONS
from aurora.core_auth import mfa as mfa_mod
from aurora.core_auth.models import PasswordResetToken, UserMfa
from fastapi.testclient import TestClient
from sqlalchemy import select

P = "/api/v1"
PW = "correct-horse-battery"
NEW_PW = "another-long-password-1"


def reg(c: TestClient, email: str = "owner@example.com", tenant: str = "Tenant One") -> dict:
    r = c.post(f"{P}/auth/register", json={"email": email, "password": PW, "display_name": "Owner",
                                           "tenant_name": tenant})
    assert r.status_code == 201, r.text
    return r.json()


def login(c: TestClient, email: str = "owner@example.com", password: str = PW, code: str | None = None):
    body = {"email": email, "password": password}
    if code is not None:
        body["mfa_code"] = code
    return c.post(f"{P}/auth/login", json=body)


def hdr(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies.get("aurora_csrf") or ""}


def enable_mfa(c: TestClient) -> tuple[str, list[str]]:
    r = c.post(f"{P}/auth/mfa/enroll", headers=hdr(c))
    assert r.status_code == 201, r.text
    secret = r.json()["secret"]
    assert r.json()["otpauth_uri"].startswith("otpauth://totp/") and r.json()["issuer"] == "Aurora"
    r = c.post(f"{P}/auth/mfa/verify", json={"code": pyotp.TOTP(secret).now()}, headers=hdr(c))
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


def advance(**kw: int) -> None:
    """Move the aurora clock forward by a fixed offset (captured once: no recursion)."""
    target = utcnow() + timedelta(**kw)
    set_clock(lambda: target)


class StubSink:
    def __init__(self) -> None:
        self.sent: list = []

    def notify(self, db, tenant_id, envelope) -> int:  # in-app inbox sink: must never receive reset tokens
        self.inbox = getattr(self, "inbox", []) + [envelope]
        return 1

    def send(self, email, link) -> None:  # out-of-band transport stub
        from types import SimpleNamespace
        self.sent.append((email, SimpleNamespace(kind=SimpleNamespace(value="password_reset"), link=link)))


@pytest.fixture
def sink() -> Iterator[StubSink]:
    s = StubSink()
    registry.register_service(SERVICE_NOTIFICATIONS, s)
    registry.register_service("password_reset_transport", s)
    yield s
    registry.unregister_service(SERVICE_NOTIFICATIONS)
    registry.unregister_service("password_reset_transport")


@pytest.fixture(autouse=True)
def _clock() -> Iterator[None]:
    yield
    set_clock(None)


# ---------------------------------------------------------------------------------------------- MFA
def test_mfa_flow_login_requires_code(client, session_factory):
    reg(client)
    assert client.get(f"{P}/auth/mfa").json() == {"enabled": False, "recovery_codes_remaining": 0, "enrolled_at": None}
    secret, codes = enable_mfa(client)
    assert len(codes) == 10
    st = client.get(f"{P}/auth/mfa").json()
    assert st["enabled"] and st["recovery_codes_remaining"] == 10 and st["enrolled_at"]
    client.cookies.clear()
    r = login(client)
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_required"
    assert "aurora_access" not in client.cookies
    r = login(client, code="000000")
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_invalid"
    assert "aurora_access" not in client.cookies
    advance(seconds=60)  # next TOTP step; the enrolment step is replay-blocked
    r = login(client, code=pyotp.TOTP(secret).at(utcnow().timestamp()))
    assert r.status_code == 200, r.text


def test_secret_encrypted_and_recovery_hashed(client, session_factory):
    reg(client)
    secret, codes = enable_mfa(client)
    with session_factory() as db:
        row = db.execute(select(UserMfa)).scalar_one()
        assert secret not in row.secret_enc
        blob = str(row.recovery)
        assert all(c not in blob and mfa_mod.normalize(c) not in blob for c in codes)
        assert all(set(r) == {"salt", "hash", "used"} for r in row.recovery)


def test_totp_replay_rejected(client):
    reg(client)
    secret, _ = enable_mfa(client)
    client.cookies.clear()
    # the enrolment code's step is consumed: the same code cannot log in
    r = login(client, code=pyotp.TOTP(secret).now())
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_invalid"


def test_recovery_code_single_use(client):
    reg(client)
    _, codes = enable_mfa(client)
    client.cookies.clear()
    assert login(client, code=codes[0]).status_code == 200
    assert client.get(f"{P}/auth/mfa").json()["recovery_codes_remaining"] == 9
    client.cookies.clear()
    r = login(client, code=codes[0])
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_invalid"
    assert login(client, code=codes[1].upper().replace("-", " ")).status_code == 200  # normalised


def test_verify_wrong_code_and_states(client):
    reg(client)
    assert client.post(f"{P}/auth/mfa/verify", json={"code": "123456"}, headers=hdr(client)).status_code == 409
    client.post(f"{P}/auth/mfa/enroll", headers=hdr(client))
    r = client.post(f"{P}/auth/mfa/verify", json={"code": "000000"}, headers=hdr(client))
    assert r.status_code == 400 and r.json()["error"]["code"] == "mfa_invalid"
    assert client.get(f"{P}/auth/mfa").json()["enabled"] is False  # still inactive; login unaffected
    assert login(client).status_code == 200


def test_enroll_twice_conflict_when_enabled(client):
    reg(client)
    enable_mfa(client)
    assert client.post(f"{P}/auth/mfa/enroll", headers=hdr(client)).status_code == 409


def test_regenerate_recovery_codes_needs_totp(client):
    reg(client)
    secret, old = enable_mfa(client)
    assert client.post(f"{P}/auth/mfa/recovery-codes", json={"code": "000000"}, headers=hdr(client)).status_code == 400
    advance(seconds=60)
    r = client.post(f"{P}/auth/mfa/recovery-codes", json={"code": pyotp.TOTP(secret).at(utcnow().timestamp())},
                    headers=hdr(client))
    assert r.status_code == 200
    new = r.json()["recovery_codes"]
    assert len(new) == 10 and not set(new) & set(old)
    client.cookies.clear()
    assert login(client, code=old[0]).status_code == 401


def test_disable_mfa(client):
    reg(client)
    secret, codes = enable_mfa(client)
    bad = client.post(f"{P}/auth/mfa/disable", json={"password": "wrong-password-x", "code": codes[0]},
                      headers=hdr(client))
    assert bad.status_code == 400
    r = client.post(f"{P}/auth/mfa/disable", json={"password": PW, "code": codes[0]}, headers=hdr(client))
    assert r.status_code == 204
    assert client.get(f"{P}/auth/mfa").json()["enabled"] is False
    client.cookies.clear()
    assert login(client).status_code == 200
    # not enabled -> 409
    assert client.post(f"{P}/auth/mfa/disable", json={"password": PW, "code": "123456"},
                       headers=hdr(client)).status_code == 409


def test_mfa_requires_auth(client):
    assert client.get(f"{P}/auth/mfa").status_code == 401
    assert client.post(f"{P}/auth/mfa/enroll").status_code == 401


def test_mfa_bruteforce_throttled(client):
    reg(client)
    enable_mfa(client)
    client.cookies.clear()
    codes = [login(client, code="000000").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


def test_mfa_audited(client, session_factory):
    from aurora.audit.models import AuditEvent
    reg(client)
    enable_mfa(client)
    with session_factory() as db:
        actions = {a for (a,) in db.execute(select(AuditEvent.action))}
    assert {"auth.mfa.enroll", "auth.mfa.enable"} <= actions


# ---------------------------------------------------------------------------------------------- password reset
def _token_from(sink: StubSink) -> str:
    link = sink.sent[-1][1].link
    return re.search(r"token=(.+)$", link).group(1)


def test_forgot_always_202_no_enumeration(client, sink):
    reg(client)
    r1 = client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    r2 = client.post(f"{P}/auth/password/forgot", json={"email": "nobody@example.com"})
    assert r1.status_code == r2.status_code == 202 and r1.json() == r2.json() == {"ok": True}
    assert len(sink.sent) == 1 and sink.sent[0][1].kind.value == "password_reset"


def test_reset_token_never_in_inbox(client, sink):
    reg(client)
    client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    assert len(sink.sent) == 1 and not getattr(sink, "inbox", [])


def test_forgot_without_notifications_module_still_202(client):
    reg(client)
    assert client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"}).status_code == 202


def test_reset_flow_single_use_and_revokes_sessions(client, sink, session_factory):
    reg(client)
    client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    token = _token_from(sink)
    with session_factory() as db:
        row = db.execute(select(PasswordResetToken)).scalar_one()
        assert token not in row.token_hash and row.token_hash != token  # only the hash is stored
    assert client.get(f"{P}/auth/me").status_code == 200
    r = client.post(f"{P}/auth/password/reset", json={"token": token, "new_password": NEW_PW})
    assert r.status_code == 204
    assert client.get(f"{P}/auth/me").status_code == 401  # old session revoked
    again = client.post(f"{P}/auth/password/reset", json={"token": token, "new_password": "yet-another-pass-2"})
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_reset_token"
    client.cookies.clear()
    assert login(client).status_code == 401
    assert login(client, password=NEW_PW).status_code == 200


def test_reset_token_expires(client, sink):
    reg(client)
    client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    token = _token_from(sink)
    advance(minutes=31)
    r = client.post(f"{P}/auth/password/reset", json={"token": token, "new_password": NEW_PW})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_reset_token"


def test_new_request_invalidates_previous_token(client, sink):
    reg(client)
    client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    first = _token_from(sink)
    client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    second = _token_from(sink)
    assert first != second
    assert client.post(f"{P}/auth/password/reset", json={"token": first, "new_password": NEW_PW}).status_code == 400
    assert client.post(f"{P}/auth/password/reset", json={"token": second, "new_password": NEW_PW}).status_code == 204


def test_reset_garbage_token_and_short_password(client):
    assert client.post(f"{P}/auth/password/reset",
                       json={"token": "x" * 43, "new_password": NEW_PW}).status_code == 400
    assert client.post(f"{P}/auth/password/reset", json={"token": "x" * 43, "new_password": "short"}).status_code == 422


def test_reset_rate_limited_per_hour(client, sink):
    reg(client)
    for _ in range(5):
        client.post(f"{P}/auth/password/forgot", json={"email": "owner@example.com"})
    assert len(sink.sent) == 3


def test_reset_inactive_user_gets_nothing(client, sink):
    reg(client)
    owner = client.get(f"{P}/auth/me").json()["user"]
    client.post(f"{P}/users", json={"email": "v@example.com", "password": PW, "display_name": "V"},
                headers=hdr(client))
    uid = next(u["id"] for u in client.get(f"{P}/users").json()["items"] if u["email"] == "v@example.com")
    assert uid != owner["id"]
    client.patch(f"{P}/users/{uid}", json={"is_active": False}, headers=hdr(client))
    assert client.post(f"{P}/auth/password/forgot", json={"email": "v@example.com"}).status_code == 202
    assert sink.sent == []


# ---------------------------------------------------------------------------------------------- sessions
def test_sessions_list_and_revoke(client, app):
    reg(client)
    other = TestClient(app, raise_server_exceptions=False)
    assert login(other).status_code == 200
    rows = client.get(f"{P}/auth/sessions").json()
    assert len(rows) == 2 and sum(r["current"] for r in rows) == 1
    target = next(r for r in rows if not r["current"])
    assert other.get(f"{P}/auth/me").status_code == 200
    assert client.delete(f"{P}/auth/sessions/{target['id']}", headers=hdr(client)).status_code == 204
    assert other.get(f"{P}/auth/me").status_code == 401
    assert len(client.get(f"{P}/auth/sessions").json()) == 1
    assert client.delete(f"{P}/auth/sessions/{target['id']}", headers=hdr(client)).status_code == 204  # idempotent


def test_cannot_revoke_foreign_session(client, app):
    reg(client)
    mine = client.get(f"{P}/auth/sessions").json()[0]["id"]
    other = TestClient(app, raise_server_exceptions=False)
    reg(other, "b@example.com", "Tenant Two")
    r = other.delete(f"{P}/auth/sessions/{mine}", headers=hdr(other))
    assert r.status_code == 404
    assert client.get(f"{P}/auth/me").status_code == 200


def test_admin_sessions_and_revoke_all_tenant_isolated(client, app):
    reg(client)
    client.post(f"{P}/users", json={"email": "m@example.com", "password": PW, "display_name": "M"},
                headers=hdr(client))
    uid = next(u["id"] for u in client.get(f"{P}/users").json()["items"] if u["email"] == "m@example.com")
    member = TestClient(app, raise_server_exceptions=False)
    assert login(member, "m@example.com").status_code == 200
    assert len(client.get(f"{P}/users/{uid}/sessions").json()) == 1
    # viewer-level user cannot use admin routes
    assert member.get(f"{P}/users/{uid}/sessions").status_code == 403
    assert member.post(f"{P}/users/{uid}/sessions/revoke-all", headers=hdr(member)).status_code == 403
    # another tenant cannot see them
    t2 = TestClient(app, raise_server_exceptions=False)
    reg(t2, "b@example.com", "Tenant Two")
    assert t2.get(f"{P}/users/{uid}/sessions").status_code == 404
    assert t2.post(f"{P}/users/{uid}/sessions/revoke-all", headers=hdr(t2)).status_code == 404
    assert client.post(f"{P}/users/{uid}/sessions/revoke-all", headers=hdr(client)).status_code == 204
    assert member.get(f"{P}/auth/me").status_code == 401
    assert client.get(f"{P}/users/{uid}/sessions").json() == []


def test_sessions_require_auth(client):
    assert client.get(f"{P}/auth/sessions").status_code == 401


# ---------------------------------------------------------------------------------------------- lockouts
def _lock(c: TestClient, email: str = "owner@example.com") -> None:
    for _ in range(5):
        assert login(c, email, password="wrong-password-xx").status_code == 401
    assert login(c, email).status_code == 429


def test_lockout_review_and_clear(client, app):
    reg(client)
    admin = TestClient(app, raise_server_exceptions=False)
    assert login(admin).status_code == 200
    victim = TestClient(app, raise_server_exceptions=False)
    victim.post(f"{P}/auth/register", json={"email": "vic@example.com", "password": PW, "display_name": "V",
                                            "tenant_name": "Other"})
    victim.cookies.clear()
    # lock out the owner from a different "ip" is not possible in TestClient; lock the victim tenant's user instead
    _lock(victim, "vic@example.com")
    assert admin.get(f"{P}/auth/lockouts").json() == []  # other tenant's lockout is invisible
    vic_admin = TestClient(app, raise_server_exceptions=False)
    r = vic_admin.post(f"{P}/auth/login", json={"email": "vic@example.com", "password": PW})
    assert r.status_code == 429
    assert vic_admin.get(f"{P}/auth/lockouts").status_code == 401


def test_lockout_visible_to_same_tenant_admin_and_clearable(client, app):
    reg(client)
    client.post(f"{P}/users", json={"email": "m@example.com", "password": PW, "display_name": "M"},
                headers=hdr(client))
    attacker = TestClient(app, raise_server_exceptions=False)
    _lock(attacker, "m@example.com")
    rows = client.get(f"{P}/auth/lockouts").json()
    assert len(rows) == 1
    row = rows[0]
    assert row["email"] == "m***@example.com" and row["failures"] >= 5 and row["locked_until"]
    assert client.post(f"{P}/auth/lockouts/{row['id']}/clear", headers=hdr(client)).status_code == 204
    assert client.get(f"{P}/auth/lockouts").json() == []
    assert login(attacker, "m@example.com").status_code == 200
    assert client.post(f"{P}/auth/lockouts/{row['id']}/clear", headers=hdr(client)).status_code == 404


def test_lockout_routes_need_users_manage(client, app):
    reg(client)
    client.post(f"{P}/users", json={"email": "m@example.com", "password": PW, "display_name": "M"},
                headers=hdr(client))
    member = TestClient(app, raise_server_exceptions=False)
    login(member, "m@example.com")
    assert member.get(f"{P}/auth/lockouts").status_code == 403
    assert member.post(f"{P}/auth/lockouts/abc/clear", headers=hdr(member)).status_code == 403


def test_lockout_clear_audited(client, app, session_factory):
    from aurora.audit.models import AuditEvent
    reg(client)
    client.post(f"{P}/users", json={"email": "m@example.com", "password": PW, "display_name": "M"},
                headers=hdr(client))
    _lock(TestClient(app, raise_server_exceptions=False), "m@example.com")
    lid = client.get(f"{P}/auth/lockouts").json()[0]["id"]
    client.post(f"{P}/auth/lockouts/{lid}/clear", headers=hdr(client))
    with session_factory() as db:
        assert "auth.lockout.clear" in {a for (a,) in db.execute(select(AuditEvent.action))}
