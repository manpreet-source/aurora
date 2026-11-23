"""auth_ext business logic: MFA enrolment, password reset, session review/revocation, lockout review."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import Settings
from ..contracts.auth import (
    LockoutOut,
    MfaEnrollOut,
    MfaStatusOut,
    MfaVerifyOut,
    SessionInfoOut,
)
from ..contracts.common import AuthContext
from ..errors import BadRequest, Conflict, NotFound, Unauthorized
from ..ids import new_token
from ..registry import get_service
from . import mfa as mfa_mod
from . import service as core
from .models import AuthSession, LoginAttempt, PasswordResetToken, User

log = logging.getLogger("aurora.core_auth")

RESET_TTL = timedelta(minutes=30)
RESET_MAX_PER_HOUR = 3


# ------------------------------------------------------------------------------------------------ MFA
def _user(db: Session, ctx: AuthContext) -> User:
    user = core.get_user(db, ctx.tenant_id, ctx.user_id)
    if user is None:
        raise Unauthorized("Not authenticated")
    return user


def mfa_status(db: Session, ctx: AuthContext) -> MfaStatusOut:
    row = mfa_mod.get(db, ctx.user_id)
    enabled = bool(row and row.enabled)
    return MfaStatusOut(enabled=enabled, recovery_codes_remaining=mfa_mod.recovery_remaining(row) if enabled else 0,
                        enrolled_at=row.enrolled_at if row and enabled else None)


def mfa_enroll(db: Session, settings: Settings, ctx: AuthContext) -> MfaEnrollOut:
    user = _user(db, ctx)
    row = mfa_mod.get(db, user.id)
    if row is not None and row.enabled:
        raise Conflict("MFA is already enabled; disable it first", code="mfa_already_enabled")
    secret = mfa_mod.new_secret()
    enc = mfa_mod.encrypt_secret(settings, secret)
    if row is None:
        row = mfa_mod.UserMfa(tenant_id=user.tenant_id, user_id=user.id, secret_enc=enc)
        db.add(row)
    else:  # re-enrolment replaces an unverified pending secret
        row.secret_enc, row.last_used_step = enc, 0
    db.flush()
    core.audit(db, ctx, "auth.mfa.enroll", tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(user.id))
    return MfaEnrollOut(secret=secret, otpauth_uri=mfa_mod.otpauth_uri(secret, user.email), issuer=mfa_mod.ISSUER)


def _failed_code(db: Session, ctx: AuthContext, ip: str, action: str) -> None:
    core._record_failure(db, ctx.email, ip)
    core.audit(db, ctx, action, tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(ctx.user_id),
               outcome="failure", details={"reason": "bad_code"})
    db.commit()
    raise BadRequest("Invalid one-time code", code="mfa_invalid")


def mfa_verify(db: Session, settings: Settings, ctx: AuthContext, *, code: str, ip: str) -> MfaVerifyOut:
    core.check_throttle(db, ctx.email, ip)
    row = mfa_mod.get(db, ctx.user_id)
    if row is None:
        raise Conflict("Start enrolment first", code="mfa_not_enrolled")
    if row.enabled:
        raise Conflict("MFA is already enabled", code="mfa_already_enabled")
    if not mfa_mod.verify_totp(settings, row, code):
        _failed_code(db, ctx, ip, "auth.mfa.verify")
    row.enabled, row.enrolled_at = True, utcnow()
    codes = mfa_mod.generate_recovery_codes(row)
    db.flush()
    core.audit(db, ctx, "auth.mfa.enable", tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(ctx.user_id))
    return MfaVerifyOut(enabled=True, recovery_codes=codes)


def _enabled_row(db: Session, ctx: AuthContext) -> mfa_mod.UserMfa:
    row = mfa_mod.get(db, ctx.user_id)
    if row is None or not row.enabled:
        raise Conflict("MFA is not enabled", code="mfa_not_enabled")
    return row


def mfa_disable(db: Session, settings: Settings, ctx: AuthContext, *, password: str, code: str, ip: str) -> None:
    core.check_throttle(db, ctx.email, ip)
    user = _user(db, ctx)
    row = _enabled_row(db, ctx)
    if not core.verify_password(user.password_hash, password):
        core._record_failure(db, ctx.email, ip)
        core.audit(db, ctx, "auth.mfa.disable", tenant_id=ctx.tenant_id, resource_type="user",
                   resource_id=str(user.id), outcome="failure", details={"reason": "bad_password"})
        db.commit()
        raise BadRequest("Current password is incorrect", code="invalid_current_password")
    if mfa_mod.verify_any(settings, row, code) is None:
        _failed_code(db, ctx, ip, "auth.mfa.disable")
    db.delete(row)
    db.flush()
    core.audit(db, ctx, "auth.mfa.disable", tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(user.id))


def mfa_regenerate_recovery(db: Session, settings: Settings, ctx: AuthContext, *, code: str, ip: str) -> list[str]:
    core.check_throttle(db, ctx.email, ip)
    row = _enabled_row(db, ctx)
    if not mfa_mod.verify_totp(settings, row, code):  # a recovery code cannot mint new recovery codes
        _failed_code(db, ctx, ip, "auth.mfa.recovery_regenerate")
    codes = mfa_mod.generate_recovery_codes(row)
    db.flush()
    core.audit(db, ctx, "auth.mfa.recovery_regenerate", tenant_id=ctx.tenant_id, resource_type="user",
               resource_id=str(ctx.user_id))
    return codes


# ------------------------------------------------------------------------------------------------ password reset
SERVICE_RESET_TRANSPORT = "password_reset_transport"  # out-of-band (email/SMS) sender: .send(email: str, link: str)


def _deliver_reset(db: Session, user: User, raw_token: str) -> bool:
    """Deliver the reset link ONLY through a real out-of-band transport. The secret is never put in the in-app inbox or
    any notification/webhook payload (a stolen access token would otherwise become account takeover). No transport
    registered (the default: there is no email transport) -> not delivered, audited as such."""
    transport = get_service(SERVICE_RESET_TRANSPORT)
    if transport is None:
        log.warning("password reset requested but no out-of-band transport is configured; token not delivered")
        return False
    try:
        transport.send(user.email, f"/reset-password?token={raw_token}")
        return True
    except Exception:  # noqa: BLE001 - delivery is best-effort; never leak existence through an error
        log.exception("password reset delivery failed")
        return False


def forgot_password(db: Session, *, email: str, ip: str | None) -> None:
    """Always returns normally (the route answers 202 regardless): no user enumeration."""
    user = db.execute(select(User).where(User.email == core.normalize_email(email))).scalar_one_or_none()
    if user is None or not user.is_active:
        return
    now = utcnow()
    recent = db.execute(select(func.count()).select_from(PasswordResetToken).where(
        PasswordResetToken.user_id == user.id, PasswordResetToken.created_at > now - timedelta(hours=1))).scalar_one()
    if recent >= RESET_MAX_PER_HOUR:
        return
    db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                PasswordResetToken.used_at.is_(None)).values(used_at=now))
    raw = new_token(32)
    db.add(PasswordResetToken(tenant_id=user.tenant_id, user_id=user.id, token_hash=core.sha256_hex(raw),
                              expires_at=now + RESET_TTL))
    db.flush()
    delivered = _deliver_reset(db, user, raw)
    core.audit(db, None, "auth.password.reset_request", tenant_id=user.tenant_id, resource_type="user",
               resource_id=str(user.id), details={"delivered": delivered, "ip": ip})


def reset_password(db: Session, *, token: str, new_password: str, ip: str | None) -> None:
    now = utcnow()
    bad = BadRequest("Reset token is invalid or expired", code="invalid_reset_token")
    row = db.execute(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == core.sha256_hex(token))).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise bad
    user = db.execute(select(User).where(User.id == row.user_id)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise bad
    claimed = cast("CursorResult[Any]", db.execute(update(PasswordResetToken).where(
        PasswordResetToken.id == row.id, PasswordResetToken.used_at.is_(None)).values(used_at=now))).rowcount
    if claimed != 1:  # lost a race with a concurrent use of the same token
        raise bad
    user.password_hash = core.hash_password(new_password)
    user.password_changed_at = now
    revoked = core.revoke_user_sessions(db, user.id, reason="password_reset")
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == user.email))
    db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                PasswordResetToken.used_at.is_(None)).values(used_at=now))
    core.audit(db, AuthContext(user_id=user.id, tenant_id=user.tenant_id, email=user.email),
               "auth.password.reset", tenant_id=user.tenant_id, resource_type="user", resource_id=str(user.id),
               details={"sessions_revoked": revoked, "ip": ip})


# ------------------------------------------------------------------------------------------------ sessions
def _info(s: AuthSession, current: uuid.UUID | None) -> SessionInfoOut:
    return SessionInfoOut(id=s.id, created_at=s.created_at, last_used_at=s.last_refreshed_at or s.created_at,
                          expires_at=s.expires_at, user_agent=s.user_agent, ip=s.ip, current=s.id == current,
                          revoked=s.revoked_at is not None)


def list_sessions(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID,
                  current: uuid.UUID | None = None) -> list[SessionInfoOut]:
    rows = db.execute(select(AuthSession).where(
        AuthSession.tenant_id == tenant_id, AuthSession.user_id == user_id, AuthSession.expires_at > utcnow(),
        AuthSession.revoked_at.is_(None)).order_by(AuthSession.created_at.desc())).scalars()
    return [_info(s, current) for s in rows]


def revoke_own_session(db: Session, ctx: AuthContext, session_id: uuid.UUID) -> None:
    s = db.execute(select(AuthSession).where(AuthSession.id == session_id, AuthSession.tenant_id == ctx.tenant_id,
                                             AuthSession.user_id == ctx.user_id)).scalar_one_or_none()
    if s is None:
        raise NotFound("Session not found")
    core.revoke_session(db, s, "user_revoked")
    core.audit(db, ctx, "auth.session.revoke", tenant_id=ctx.tenant_id, resource_type="session",
               resource_id=str(s.id), details={"own": True, "current": s.id == ctx.session_id})


def admin_list_sessions(db: Session, ctx: AuthContext, user_id: uuid.UUID) -> list[SessionInfoOut]:
    core.require_user(db, ctx.tenant_id, user_id)
    return list_sessions(db, ctx.tenant_id, user_id)


def admin_revoke_all(db: Session, ctx: AuthContext, user_id: uuid.UUID) -> int:
    user = core.require_user(db, ctx.tenant_id, user_id)
    n = core.revoke_user_sessions(db, user.id, reason="admin_revoked")
    core.audit(db, ctx, "auth.session.revoke", tenant_id=ctx.tenant_id, resource_type="user",
               resource_id=str(user.id), details={"all": True, "revoked": n})
    return n


# ------------------------------------------------------------------------------------------------ lockouts
def _lockout_id(email: str, ip: str) -> str:
    return core.sha256_hex(f"{email}|{ip}")[:32]


def _mask(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


def _groups(db: Session, tenant_id: uuid.UUID) -> dict[str, list[LoginAttempt]]:
    """Recent failures per (email, ip), restricted to emails of users in the caller's tenant."""
    since = utcnow() - core.FAILURE_WINDOW
    emails = select(User.email).where(User.tenant_id == tenant_id)
    rows = db.execute(select(LoginAttempt).where(LoginAttempt.created_at > since, LoginAttempt.email.in_(emails))
                      .order_by(LoginAttempt.created_at)).scalars()
    out: dict[str, list[LoginAttempt]] = {}
    for r in rows:
        out.setdefault(_lockout_id(r.email, r.ip), []).append(r)
    return out


def list_lockouts(db: Session, ctx: AuthContext) -> list[LockoutOut]:
    res = []
    for lid, rows in _groups(db, ctx.tenant_id).items():
        if len(rows) < core.MAX_FAILURES:
            continue
        res.append(LockoutOut(id=lid, email=_mask(rows[0].email), ip=rows[0].ip, failures=len(rows),
                              locked_until=rows[0].created_at + core.FAILURE_WINDOW,
                              last_failure_at=rows[-1].created_at))
    return sorted(res, key=lambda x: x.last_failure_at or utcnow(), reverse=True)


def clear_lockout(db: Session, ctx: AuthContext, lockout_id: str) -> None:
    rows = _groups(db, ctx.tenant_id).get(lockout_id)
    if not rows:
        raise NotFound("Lockout not found")
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == rows[0].email, LoginAttempt.ip == rows[0].ip))
    core.audit(db, ctx, "auth.lockout.clear", tenant_id=ctx.tenant_id, resource_type="lockout",
               resource_id=lockout_id, details={"failures": len(rows)})
