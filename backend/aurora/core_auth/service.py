"""core_auth business logic: passwords, JWT, sessions, refresh rotation, throttling, users, request resolver.

All DB access for the module lives here. Functions that must persist a security-relevant state change *before*
raising (revocation on refresh reuse, failed-login audit) call ``db.commit()`` explicitly, because the request
session rolls back when an exception propagates.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import Settings
from ..contracts.auth import SessionOut, TenantOut, UserOut
from ..contracts.common import AuthContext
from ..contracts.rbac import DEFAULT_ROLE_PERMISSIONS, permissions_for_roles
from ..errors import BadRequest, Conflict, Forbidden, NotFound, RateLimited, Unauthorized, ValidationFailed
from ..ids import new_id, new_token
from ..pagination import paginate
from . import mfa as mfa_mod
from .models import AuthSession, LoginAttempt, RefreshToken, Tenant, User

log = logging.getLogger("aurora.core_auth")

MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
INVALID_CREDENTIALS = "Invalid email or password"

_hasher = PasswordHasher()  # argon2-cffi defaults = Argon2id
# Verified against when the account does not exist, so unknown/known emails cost the same.
_DUMMY_HASH = _hasher.hash("aurora-dummy-password-for-constant-time")
_warned: set[str] = set()


# --------------------------------------------------------------------------------------------- helpers
def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        log.warning(msg)


def audit(db: Session, ctx: AuthContext | None, action: str, *, tenant_id: uuid.UUID | None = None,
          resource_type: str | None = None, resource_id: str | None = None, outcome: str = "success",
          details: dict[str, Any] | None = None) -> None:
    """Record an audit event if the audit module is loaded (lower layer; lazily imported). Never pass secrets."""
    try:
        from aurora.audit import service as audit_service
    except ImportError:
        _warn_once("audit", "audit module not available; core_auth events are not being audited")
        return
    audit_service.record(db, ctx, action, resource_type=resource_type, resource_id=resource_id, outcome=outcome,
                         details=details, tenant_id=tenant_id)


def _custom_roles(db: Session, tenant_id: uuid.UUID) -> dict[str, frozenset[str]]:
    try:
        from aurora.rbac import service as rbac_service
    except ImportError:
        _warn_once("rbac", "rbac module not available; using DEFAULT_ROLE_PERMISSIONS only")
        return {}
    return rbac_service.custom_role_permissions(db, tenant_id)


def permissions_of(db: Session, tenant_id: uuid.UUID, roles: list[str]) -> frozenset[str]:
    return permissions_for_roles(roles, _custom_roles(db, tenant_id))


def validate_roles(db: Session, tenant_id: uuid.UUID, roles: list[str]) -> list[str]:
    known = set(DEFAULT_ROLE_PERMISSIONS) | set(_custom_roles(db, tenant_id))
    unknown = sorted(set(roles) - known)
    if unknown:
        raise ValidationFailed("Unknown role(s)", details={"unknown_roles": unknown})
    return list(dict.fromkeys(roles))  # de-duplicate, keep order


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "tenant"


# --------------------------------------------------------------------------------------------- JWT
@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    session_id: uuid.UUID
    expires_at: datetime
    jti: str


def issue_access_token(settings: Settings, user: User, session_id: uuid.UUID) -> tuple[str, datetime]:
    now = utcnow()
    exp = now + timedelta(minutes=settings.access_ttl_minutes)
    payload = {"sub": str(user.id), "tid": str(user.tenant_id), "sid": str(session_id),
               "iss": settings.jwt_issuer, "iat": int(now.timestamp()), "exp": int(exp.timestamp()),
               "jti": new_id().hex}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm), exp


def decode_access_token(settings: Settings, token: str, *, verify_expiry: bool = True) -> AccessClaims:
    try:
        data = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm],
                          issuer=settings.jwt_issuer,
                          options={"require": ["exp", "iat", "sub", "tid", "sid", "jti", "iss"],
                                   "verify_exp": False, "verify_iat": False, "verify_nbf": False})
        exp = datetime.fromtimestamp(int(data["exp"]), tz=utcnow().tzinfo)
        if verify_expiry and exp <= utcnow():  # checked against aurora.clock so tests can control time
            raise Unauthorized("Access token expired")
        return AccessClaims(uuid.UUID(data["sub"]), uuid.UUID(data["tid"]), uuid.UUID(data["sid"]), exp,
                            str(data["jti"]))
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise Unauthorized("Invalid access token") from exc


# --------------------------------------------------------------------------------------------- sessions
@dataclass(frozen=True)
class IssuedTokens:
    access: str
    access_expires_at: datetime
    refresh: str
    refresh_expires_at: datetime
    csrf: str
    session_id: uuid.UUID


def _new_refresh(db: Session, settings: Settings, session: AuthSession) -> tuple[str, datetime]:
    raw = new_token(32)  # 256 bits
    exp = utcnow() + timedelta(days=settings.refresh_ttl_days)
    db.add(RefreshToken(tenant_id=session.tenant_id, session_id=session.id, token_hash=sha256_hex(raw),
                        expires_at=exp))
    session.expires_at = exp
    return raw, exp


def create_session(db: Session, settings: Settings, user: User, *, ip: str | None,
                   user_agent: str | None) -> IssuedTokens:
    session = AuthSession(tenant_id=user.tenant_id, user_id=user.id, expires_at=utcnow(), ip=ip,
                          user_agent=(user_agent or "")[:255] or None)
    db.add(session)
    db.flush()
    refresh, refresh_exp = _new_refresh(db, settings, session)
    access, access_exp = issue_access_token(settings, user, session.id)
    db.flush()
    return IssuedTokens(access, access_exp, refresh, refresh_exp, new_token(32), session.id)


def revoke_session(db: Session, session: AuthSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        session.revoked_reason = reason
        db.flush()


def revoke_user_sessions(db: Session, user_id: uuid.UUID, *, reason: str,
                         except_session: uuid.UUID | None = None) -> int:
    stmt = select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if except_session is not None:
        stmt = stmt.where(AuthSession.id != except_session)
    sessions = list(db.execute(stmt).scalars())
    for s in sessions:
        revoke_session(db, s, reason)
    return len(sessions)


def _active_user_and_tenant(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> tuple[User, Tenant] | None:
    user = db.execute(select(User).where(User.id == user_id, User.tenant_id == tenant_id)).scalar_one_or_none()
    tenant = db.get(Tenant, tenant_id)
    if user is None or tenant is None or not user.is_active or not tenant.is_active:
        return None
    return user, tenant


# --------------------------------------------------------------------------------------------- throttling
def _failures(db: Session, email: str, ip: str) -> list[datetime]:
    since = utcnow() - FAILURE_WINDOW
    return list(db.execute(select(LoginAttempt.created_at).where(
        LoginAttempt.email == email, LoginAttempt.ip == ip, LoginAttempt.created_at > since
    ).order_by(LoginAttempt.created_at)).scalars())


def check_throttle(db: Session, email: str, ip: str) -> None:
    fails = _failures(db, email, ip)
    if len(fails) >= MAX_FAILURES:
        retry = max(1, int((fails[0] + FAILURE_WINDOW - utcnow()).total_seconds()) + 1)
        raise RateLimited("Too many failed login attempts; try again later",
                          details={"retry_after_seconds": retry}, headers={"Retry-After": str(retry)})


def _record_failure(db: Session, email: str, ip: str) -> None:
    db.add(LoginAttempt(email=email, ip=ip))
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < utcnow() - FAILURE_WINDOW))
    db.flush()


def _clear_failures(db: Session, email: str, ip: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email, LoginAttempt.ip == ip))


# --------------------------------------------------------------------------------------------- auth flows
def _create_tenant_with_owner(db: Session, *, tenant_name: str, email: str, password: str,
                              display_name: str) -> tuple[Tenant, User]:
    if db.execute(select(User.id).where(User.email == email)).first() is not None:
        raise Conflict("An account with this email already exists", code="email_taken")
    slug = _slugify(tenant_name)
    if db.execute(select(Tenant.id).where(Tenant.slug == slug)).first() is not None:
        slug = f"{slug}-{new_id().hex[:8]}"
    tenant = Tenant(name=tenant_name, slug=slug)
    db.add(tenant)
    db.flush()
    user = User(tenant_id=tenant.id, email=email, password_hash=hash_password(password),
                display_name=display_name, roles=["owner"])
    db.add(user)
    db.flush()
    return tenant, user


def register(db: Session, settings: Settings, *, email: str, password: str, display_name: str, tenant_name: str,
             ip: str | None, user_agent: str | None, request_id: str | None) -> tuple[User, Tenant, IssuedTokens]:
    if not settings.allow_registration:
        raise Forbidden("Registration is disabled", code="registration_disabled")
    tenant, user = _create_tenant_with_owner(db, tenant_name=tenant_name, email=normalize_email(email),
                                             password=password, display_name=display_name)
    tokens = create_session(db, settings, user, ip=ip, user_agent=user_agent)
    user.last_login_at = utcnow()
    ctx = AuthContext(user_id=user.id, tenant_id=tenant.id, email=user.email, roles=user.roles,
                      permissions=frozenset({"*"}), session_id=tokens.session_id, request_id=request_id)
    audit(db, ctx, "auth.register", tenant_id=tenant.id, resource_type="user", resource_id=str(user.id),
          details={"tenant_id": str(tenant.id)})
    return user, tenant, tokens


def login(db: Session, settings: Settings, *, email: str, password: str, ip: str, user_agent: str | None,
          request_id: str | None, mfa_code: str | None = None) -> tuple[User, Tenant, IssuedTokens]:
    email = normalize_email(email)
    check_throttle(db, email, ip)
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    password_ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)  # same cost either way
    pair = _active_user_and_tenant(db, user.tenant_id, user.id) if user else None
    if user is None or not password_ok or pair is None:
        _record_failure(db, email, ip)
        if user:
            reason = "inactive" if password_ok and pair is None else "bad_password"
            audit(db, AuthContext(user_id=user.id, tenant_id=user.tenant_id, email=user.email,
                                  request_id=request_id),
                  "auth.login_failed", tenant_id=user.tenant_id, resource_type="user", resource_id=str(user.id),
                  outcome="failure", details={"reason": reason, "ip": ip})
        db.commit()  # persist the failure record before the error rolls the request session back
        raise Unauthorized(INVALID_CREDENTIALS)
    user, tenant = pair
    mfa_row = mfa_mod.get(db, user.id)
    if mfa_row is not None and mfa_row.enabled:
        if not mfa_code:
            raise Unauthorized("A one-time code is required", code="mfa_required")
        method = mfa_mod.verify_any(settings, mfa_row, mfa_code)
        if method is None:
            _record_failure(db, email, ip)  # wrong codes count toward the throttle
            audit(db, AuthContext(user_id=user.id, tenant_id=user.tenant_id, email=user.email,
                                  request_id=request_id),
                  "auth.login_failed", tenant_id=user.tenant_id, resource_type="user", resource_id=str(user.id),
                  outcome="failure", details={"reason": "bad_mfa_code", "ip": ip})
            db.commit()
            raise Unauthorized("Invalid one-time code", code="mfa_invalid")
        if method == "recovery":
            audit(db, AuthContext(user_id=user.id, tenant_id=user.tenant_id, email=user.email,
                                  request_id=request_id),
                  "auth.mfa.recovery_used", tenant_id=user.tenant_id, resource_type="user",
                  resource_id=str(user.id), details={"remaining": mfa_mod.recovery_remaining(mfa_row)})
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    _clear_failures(db, email, ip)
    user.last_login_at = utcnow()
    tokens = create_session(db, settings, user, ip=ip, user_agent=user_agent)
    perms = permissions_of(db, tenant.id, user.roles)
    audit(db, AuthContext(user_id=user.id, tenant_id=tenant.id, email=user.email, roles=user.roles,
                          permissions=perms, session_id=tokens.session_id, request_id=request_id),
          "auth.login", tenant_id=tenant.id, resource_type="session", resource_id=str(tokens.session_id))
    return user, tenant, tokens


def refresh(db: Session, settings: Settings, *, raw_token: str | None, ip: str | None,
            request_id: str | None) -> tuple[User, Tenant, IssuedTokens]:
    if not raw_token:
        raise Unauthorized("Missing refresh token")
    token = db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw_token))
                       ).scalar_one_or_none()
    if token is None:
        raise Unauthorized("Invalid refresh token")
    session = db.get(AuthSession, token.session_id)
    if session is None or session.revoked_at is not None:
        raise Unauthorized("Session is no longer valid")
    now = utcnow()
    if token.rotated_at is not None:
        # A consumed token was presented again: treat as theft and kill the whole family.
        revoke_session(db, session, "refresh_reuse")
        audit(db, AuthContext(user_id=session.user_id, tenant_id=session.tenant_id, request_id=request_id),
              "auth.refresh", tenant_id=session.tenant_id, resource_type="session", resource_id=str(session.id),
              outcome="failure", details={"reason": "refresh_token_reuse", "ip": ip})
        db.commit()
        raise Unauthorized("Refresh token reuse detected; session revoked")
    if token.expires_at <= now or session.expires_at <= now:
        revoke_session(db, session, "expired")
        db.commit()
        raise Unauthorized("Session expired")
    pair = _active_user_and_tenant(db, session.tenant_id, session.user_id)
    if pair is None:
        revoke_session(db, session, "user_inactive")
        db.commit()
        raise Unauthorized("Session is no longer valid")
    user, tenant = pair
    token.rotated_at = now
    session.last_refreshed_at = now
    new_refresh, refresh_exp = _new_refresh(db, settings, session)
    access, access_exp = issue_access_token(settings, user, session.id)
    db.flush()
    perms = permissions_of(db, tenant.id, user.roles)
    audit(db, AuthContext(user_id=user.id, tenant_id=tenant.id, email=user.email, roles=user.roles,
                          permissions=perms, session_id=session.id, request_id=request_id),
          "auth.refresh", tenant_id=tenant.id, resource_type="session", resource_id=str(session.id))
    return user, tenant, IssuedTokens(access, access_exp, new_refresh, refresh_exp, new_token(32), session.id)


def logout(db: Session, settings: Settings, *, raw_refresh: str | None, access_token: str | None,
           request_id: str | None) -> bool:
    """Revoke the session identified by the refresh cookie or (expired-tolerant) access token. Idempotent."""
    session: AuthSession | None = None
    if raw_refresh:
        tok = db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw_refresh))
                         ).scalar_one_or_none()
        session = db.get(AuthSession, tok.session_id) if tok else None
    if session is None and access_token:
        try:
            claims = decode_access_token(settings, access_token, verify_expiry=False)
            session = db.get(AuthSession, claims.session_id)
        except Unauthorized:
            session = None
    if session is None or session.revoked_at is not None:
        return False
    revoke_session(db, session, "logout")
    audit(db, AuthContext(user_id=session.user_id, tenant_id=session.tenant_id, session_id=session.id,
                          request_id=request_id),
          "auth.logout", tenant_id=session.tenant_id, resource_type="session", resource_id=str(session.id))
    return True


def change_password(db: Session, ctx: AuthContext, *, current: str, new: str, ip: str) -> int:
    """Returns the number of other sessions revoked."""
    check_throttle(db, ctx.email, ip)
    user = get_user(db, ctx.tenant_id, ctx.user_id)
    if user is None:
        raise Unauthorized("Not authenticated")
    if not verify_password(user.password_hash, current):
        _record_failure(db, ctx.email, ip)
        audit(db, ctx, "auth.password_change", tenant_id=ctx.tenant_id, resource_type="user",
              resource_id=str(user.id), outcome="failure", details={"reason": "bad_current_password"})
        db.commit()
        raise BadRequest("Current password is incorrect", code="invalid_current_password")
    if verify_password(user.password_hash, new):
        raise ValidationFailed("New password must differ from the current one")
    user.password_hash = hash_password(new)
    user.password_changed_at = utcnow()
    _clear_failures(db, ctx.email, ip)
    revoked = revoke_user_sessions(db, user.id, reason="password_change", except_session=ctx.session_id)
    audit(db, ctx, "auth.password_change", tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(user.id),
          details={"other_sessions_revoked": revoked})
    return revoked


# --------------------------------------------------------------------------------------------- request resolver
def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() or None if scheme.lower() == "bearer" else None


def check_csrf(request: Request, settings: Settings) -> None:
    cookie = request.cookies.get(settings.csrf_cookie)
    header = request.headers.get(settings.csrf_header)
    if not cookie or not header or not hmac.compare_digest(cookie.encode(), header.encode()):
        raise Forbidden("CSRF token missing or invalid", code="forbidden")


def resolve_request(request: Request, db: Session, settings: Settings) -> AuthContext | None:
    """Resolver registered with aurora.deps. None => unauthenticated; raises Unauthorized/Forbidden for bad creds."""
    bearer = _bearer(request)
    token = bearer or request.cookies.get(settings.access_cookie)
    if not token:
        return None
    claims = decode_access_token(settings, token)
    if bearer is None and request.method in UNSAFE_METHODS:
        check_csrf(request, settings)  # cookie-authenticated unsafe request: double-submit check
    session = db.get(AuthSession, claims.session_id)
    now = utcnow()
    if (session is None or session.revoked_at is not None or session.expires_at <= now
            or session.user_id != claims.user_id or session.tenant_id != claims.tenant_id):
        raise Unauthorized("Session is no longer valid")
    pair = _active_user_and_tenant(db, claims.tenant_id, claims.user_id)
    if pair is None:
        raise Unauthorized("Account is deactivated")
    user, _tenant = pair
    request.state.auth_expires_at = claims.expires_at
    return AuthContext(user_id=user.id, tenant_id=user.tenant_id, email=user.email, roles=list(user.roles),
                       permissions=permissions_of(db, user.tenant_id, list(user.roles)),
                       session_id=session.id, request_id=getattr(request.state, "request_id", None))


# --------------------------------------------------------------------------------------------- views
def user_out(user: User) -> UserOut:
    return UserOut.model_validate(user)


def session_out(db: Session, user: User, tenant: Tenant, *, expires_at: datetime, csrf: str) -> SessionOut:
    perms = sorted(permissions_of(db, tenant.id, list(user.roles)))
    return SessionOut(user=user_out(user), tenant=TenantOut.model_validate(tenant), permissions=perms,
                      expires_at=expires_at, csrf_token=csrf)


# --------------------------------------------------------------------------------------------- users
def get_user(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User | None:
    """Tenant-scoped lookup; None if absent or in another tenant."""
    return db.execute(select(User).where(User.id == user_id, User.tenant_id == tenant_id)).scalar_one_or_none()


def get_tenant(db: Session, tenant_id: uuid.UUID) -> Tenant | None:
    return db.get(Tenant, tenant_id)


def require_user(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = get_user(db, tenant_id, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


def list_users(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
               q: str | None) -> tuple[list[User], str | None]:
    stmt = select(User).where(User.tenant_id == ctx.tenant_id)
    if q:
        esc = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(or_(func.lower(User.email).like(f"%{esc}%", escape="\\"),
                              func.lower(User.display_name).like(f"%{esc}%", escape="\\")))
    return paginate(db, stmt, User, limit=limit, cursor=cursor)


def _assert_can_grant(db: Session, ctx: AuthContext, roles: list[str]) -> None:
    """No privilege escalation: a non-owner cannot assign roles carrying permissions they lack."""
    if ctx.can("*"):
        return
    wanted = permissions_of(db, ctx.tenant_id, roles)
    if "*" in wanted or not wanted <= ctx.permissions:
        raise Forbidden("Cannot grant a role with permissions you do not hold", code="permission_denied",
                        details={"roles": roles})


def create_user(db: Session, ctx: AuthContext, *, email: str, password: str, display_name: str,
                roles: list[str]) -> User:
    email = normalize_email(email)
    roles = validate_roles(db, ctx.tenant_id, roles)
    _assert_can_grant(db, ctx, roles)
    if db.execute(select(User.id).where(User.email == email)).first() is not None:
        raise Conflict("An account with this email already exists", code="email_taken")
    user = User(tenant_id=ctx.tenant_id, email=email, password_hash=hash_password(password),
                display_name=display_name, roles=roles)
    db.add(user)
    db.flush()
    audit(db, ctx, "user.create", tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(user.id),
          details={"roles": roles})
    return user


def count_active_with_role(db: Session, tenant_id: uuid.UUID, role: str) -> int:
    users = db.execute(select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True))).scalars()
    return sum(1 for u in users if role in u.roles)


def update_user(db: Session, ctx: AuthContext, user_id: uuid.UUID, *, display_name: str | None,
                is_active: bool | None) -> User:
    user = require_user(db, ctx.tenant_id, user_id)
    if user.id != ctx.user_id and (display_name is not None or is_active is not None):
        _assert_can_grant(db, ctx, list(user.roles))  # no modifying/locking out a superior
    changes: dict[str, Any] = {}
    if display_name is not None and display_name != user.display_name:
        user.display_name = display_name
        changes["display_name"] = True
    action = "user.update"
    if is_active is not None and is_active != user.is_active:
        if not is_active:
            if user.id == ctx.user_id:
                raise Conflict("You cannot deactivate your own account", code="cannot_deactivate_self")
            if "owner" in user.roles and count_active_with_role(db, ctx.tenant_id, "owner") <= 1:
                raise Conflict("Cannot deactivate the last active owner", code="last_owner")
            action = "user.deactivate"
        user.is_active = is_active
        changes["is_active"] = is_active
        if not is_active:
            changes["sessions_revoked"] = revoke_user_sessions(db, user.id, reason="user_deactivated")
    if changes:
        db.flush()
        audit(db, ctx, action, tenant_id=ctx.tenant_id, resource_type="user", resource_id=str(user.id),
              details=changes)
    return user


def set_user_roles(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str]) -> User:
    """For rbac (L3): replace a user's roles. Validates role names; policy checks (last owner, escalation) are rbac's."""
    user = require_user(db, tenant_id, user_id)
    user.roles = validate_roles(db, tenant_id, roles)
    db.flush()
    return user


# --------------------------------------------------------------------------------------------- bootstrap
def bootstrap_admin(db: Session, *, email: str, password: str, display_name: str, tenant_name: str) -> User | None:
    """Create the first tenant+owner when the instance has no users. Returns None if users already exist."""
    if db.execute(select(User.id).limit(1)).first() is not None:
        return None
    _tenant, user = _create_tenant_with_owner(db, tenant_name=tenant_name, email=normalize_email(email),
                                              password=password, display_name=display_name)
    audit(db, None, "user.create", tenant_id=user.tenant_id, resource_type="user", resource_id=str(user.id),
          details={"bootstrap": True, "roles": ["owner"]})
    return user


SESSION_RETENTION = timedelta(days=7)


def prune_expired(db: Session) -> dict[str, int]:
    """Housekeeping: drop sessions (and their refresh tokens) that expired or were revoked over a week ago,
    plus rotated/expired refresh tokens of live sessions."""
    cutoff = utcnow() - SESSION_RETENTION
    dead = select(AuthSession.id).where(or_(AuthSession.expires_at < cutoff, AuthSession.revoked_at < cutoff))
    tokens = cast("CursorResult[Any]", db.execute(delete(RefreshToken).where(RefreshToken.session_id.in_(dead)))).rowcount or 0
    tokens += cast("CursorResult[Any]", db.execute(delete(RefreshToken).where(
        or_(RefreshToken.expires_at < cutoff, RefreshToken.rotated_at < cutoff)))).rowcount or 0
    sessions = cast("CursorResult[Any]", db.execute(delete(AuthSession).where(
        or_(AuthSession.expires_at < cutoff, AuthSession.revoked_at < cutoff)))).rowcount or 0
    return {"sessions": sessions, "refresh_tokens": tokens}
