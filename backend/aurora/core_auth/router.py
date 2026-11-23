"""core_auth routes (thin; logic in service.py). Mounted at /api/v1 by aurora.main."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import cast

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from ..config import Settings
from ..contracts.auth import (
    ForgotPasswordIn,
    LockoutOut,
    LoginIn,
    MeOut,
    MfaDisableIn,
    MfaEnrollOut,
    MfaStatusOut,
    MfaVerifyIn,
    MfaVerifyOut,
    PasswordChangeIn,
    RecoveryCodesOut,
    RegisterIn,
    ResetPasswordIn,
    SessionInfoOut,
    SessionOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from ..contracts.common import AuthContext, Ok, Page
from ..deps import get_auth_context, get_settings, get_system_db, get_tenant_db, require_permissions
from ..errors import NotFound, Unauthorized
from ..idempotency import IdempotencyGuard
from ..ids import new_token
from . import ext_service, service
from .models import User

router = APIRouter(tags=["core_auth"])


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"  # X-Forwarded-For is deliberately not trusted


def _rid(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _set_cookie(response: Response, settings: Settings, key: str, value: str, *, max_age: int, httponly: bool,
                path: str = "/") -> None:
    response.set_cookie(key, value, max_age=max_age, path=path, httponly=httponly, secure=settings.cookie_secure,
                        samesite=settings.cookie_samesite)


def _set_session_cookies(response: Response, settings: Settings, t: service.IssuedTokens) -> None:
    _set_cookie(response, settings, settings.access_cookie, t.access, max_age=settings.access_ttl_minutes * 60,
                httponly=True)
    _set_cookie(response, settings, settings.refresh_cookie, t.refresh, max_age=settings.refresh_ttl_days * 86400,
                httponly=True, path=f"{settings.api_prefix}/auth")
    _set_cookie(response, settings, settings.csrf_cookie, t.csrf, max_age=settings.refresh_ttl_days * 86400,
                httponly=False)


def _clear_cookies(response: Response, settings: Settings) -> None:
    for key, path, httponly in ((settings.access_cookie, "/", True),
                                (settings.refresh_cookie, f"{settings.api_prefix}/auth", True),
                                (settings.csrf_cookie, "/", False)):
        response.delete_cookie(key, path=path, httponly=httponly, secure=settings.cookie_secure,
                               samesite=settings.cookie_samesite)


@router.post("/auth/register", response_model=SessionOut, status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_system_db),
             settings: Settings = Depends(get_settings)) -> SessionOut:
    user, tenant, tokens = service.register(
        db, settings, email=body.email, password=body.password, display_name=body.display_name,
        tenant_name=body.tenant_name, ip=_ip(request), user_agent=request.headers.get("user-agent"),
        request_id=_rid(request))
    _set_session_cookies(response, settings, tokens)
    return service.session_out(db, user, tenant, expires_at=tokens.access_expires_at, csrf=tokens.csrf)


@router.post("/auth/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_system_db),
          settings: Settings = Depends(get_settings)) -> SessionOut:
    user, tenant, tokens = service.login(
        db, settings, email=body.email, password=body.password, ip=_ip(request),
        user_agent=request.headers.get("user-agent"), request_id=_rid(request), mfa_code=body.mfa_code)
    _set_session_cookies(response, settings, tokens)
    return service.session_out(db, user, tenant, expires_at=tokens.access_expires_at, csrf=tokens.csrf)


@router.post("/auth/refresh", response_model=SessionOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_system_db),
            settings: Settings = Depends(get_settings)) -> SessionOut:
    raw = request.cookies.get(settings.refresh_cookie)
    if raw:
        service.check_csrf(request, settings)  # refresh is cookie-authenticated and unsafe => double-submit
    user, tenant, tokens = service.refresh(db, settings, raw_token=raw, ip=_ip(request), request_id=_rid(request))
    _set_session_cookies(response, settings, tokens)
    return service.session_out(db, user, tenant, expires_at=tokens.access_expires_at, csrf=tokens.csrf)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, db: Session = Depends(get_system_db), settings: Settings = Depends(get_settings)) -> Response:
    bearer = request.headers.get("authorization", "")
    access = bearer[7:].strip() if bearer.lower().startswith("bearer ") else request.cookies.get(settings.access_cookie)
    service.logout(db, settings, raw_refresh=request.cookies.get(settings.refresh_cookie), access_token=access,
                   request_id=_rid(request))
    response = Response(status_code=204)
    _clear_cookies(response, settings)
    return response


@router.get("/auth/me", response_model=MeOut)
def me(request: Request, response: Response, ctx: AuthContext = Depends(get_auth_context),
       db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> MeOut:
    user = service.get_user(db, ctx.tenant_id, ctx.user_id)
    tenant = service.get_tenant(db, ctx.tenant_id)
    if user is None or tenant is None:
        raise Unauthorized("Not authenticated")
    csrf = request.cookies.get(settings.csrf_cookie)
    if not csrf:  # bearer/script callers or an expired csrf cookie: mint one so cookie flows can recover
        csrf = new_token(32)
        _set_cookie(response, settings, settings.csrf_cookie, csrf, max_age=settings.refresh_ttl_days * 86400,
                    httponly=False)
    expires_at = cast("datetime", getattr(request.state, "auth_expires_at", None))  # always set by get_auth
    return MeOut(**service.session_out(db, user, tenant, expires_at=expires_at, csrf=csrf).model_dump())


@router.post("/auth/password", status_code=204)
def change_password(body: PasswordChangeIn, request: Request, ctx: AuthContext = Depends(get_auth_context),
                    db: Session = Depends(get_tenant_db)) -> Response:
    service.change_password(db, ctx, current=body.current_password, new=body.new_password, ip=_ip(request))
    return Response(status_code=204)


@router.get("/auth/mfa", response_model=MfaStatusOut)
def mfa_status(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_tenant_db)) -> MfaStatusOut:
    return ext_service.mfa_status(db, ctx)


@router.post("/auth/mfa/enroll", response_model=MfaEnrollOut, status_code=201)
def mfa_enroll(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_tenant_db),
               settings: Settings = Depends(get_settings)) -> MfaEnrollOut:
    return ext_service.mfa_enroll(db, settings, ctx)


@router.post("/auth/mfa/verify", response_model=MfaVerifyOut)
def mfa_verify(body: MfaVerifyIn, request: Request, ctx: AuthContext = Depends(get_auth_context),
               db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> MfaVerifyOut:
    return ext_service.mfa_verify(db, settings, ctx, code=body.code, ip=_ip(request))


@router.post("/auth/mfa/disable", status_code=204)
def mfa_disable(body: MfaDisableIn, request: Request, ctx: AuthContext = Depends(get_auth_context),
                db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> Response:
    ext_service.mfa_disable(db, settings, ctx, password=body.password, code=body.code, ip=_ip(request))
    return Response(status_code=204)


@router.post("/auth/mfa/recovery-codes", response_model=RecoveryCodesOut)
def mfa_recovery_codes(body: MfaVerifyIn, request: Request, ctx: AuthContext = Depends(get_auth_context),
                       db: Session = Depends(get_tenant_db),
                       settings: Settings = Depends(get_settings)) -> RecoveryCodesOut:
    return RecoveryCodesOut(recovery_codes=ext_service.mfa_regenerate_recovery(db, settings, ctx, code=body.code,
                                                                               ip=_ip(request)))


@router.post("/auth/password/forgot", response_model=Ok, status_code=202)
def forgot_password(body: ForgotPasswordIn, request: Request, db: Session = Depends(get_system_db)) -> Ok:
    ext_service.forgot_password(db, email=body.email, ip=_ip(request))
    return Ok()


@router.post("/auth/password/reset", status_code=204)
def reset_password(body: ResetPasswordIn, request: Request, db: Session = Depends(get_system_db)) -> Response:
    ext_service.reset_password(db, token=body.token, new_password=body.new_password, ip=_ip(request))
    return Response(status_code=204)


@router.get("/auth/sessions", response_model=list[SessionInfoOut])
def list_my_sessions(ctx: AuthContext = Depends(get_auth_context),
                     db: Session = Depends(get_tenant_db)) -> list[SessionInfoOut]:
    return ext_service.list_sessions(db, ctx.tenant_id, ctx.user_id, ctx.session_id)


@router.delete("/auth/sessions/{id}", status_code=204)
def revoke_my_session(id: uuid.UUID, ctx: AuthContext = Depends(get_auth_context),
                      db: Session = Depends(get_tenant_db)) -> Response:
    ext_service.revoke_own_session(db, ctx, id)
    return Response(status_code=204)


@router.get("/auth/lockouts", response_model=list[LockoutOut])
def list_lockouts(ctx: AuthContext = Depends(require_permissions("users:manage")),
                  db: Session = Depends(get_tenant_db)) -> list[LockoutOut]:
    return ext_service.list_lockouts(db, ctx)


@router.post("/auth/lockouts/{id}/clear", status_code=204)
def clear_lockout(id: str, ctx: AuthContext = Depends(require_permissions("users:manage")),
                  db: Session = Depends(get_tenant_db)) -> Response:
    ext_service.clear_lockout(db, ctx, id)
    return Response(status_code=204)


@router.get("/users", response_model=Page[UserOut])
def list_users(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, q: str | None = Query(None, max_length=200),
               ctx: AuthContext = Depends(require_permissions("users:read")),
               db: Session = Depends(get_tenant_db)) -> Page[UserOut]:
    rows, nxt = service.list_users(db, ctx, limit=limit, cursor=cursor, q=q)
    return Page[UserOut](items=[service.user_out(u) for u in rows], next_cursor=nxt)


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, request: Request, ctx: AuthContext = Depends(require_permissions("users:manage")),
                db: Session = Depends(get_tenant_db)):  # noqa: ANN201 - may return a replayed JSONResponse
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())  # only the SHA-256 is stored
    if guard.replay is not None:
        return guard.replay
    user: User = service.create_user(db, ctx, email=body.email, password=body.password,
                                     display_name=body.display_name, roles=body.roles)
    return guard.store(201, service.user_out(user).model_dump(mode="json"))


@router.get("/users/{id}", response_model=UserOut)
def get_user(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("users:read")),
             db: Session = Depends(get_tenant_db)) -> UserOut:
    user = service.get_user(db, ctx.tenant_id, id)
    if user is None:
        raise NotFound("User not found")
    return service.user_out(user)


@router.patch("/users/{id}", response_model=UserOut)
def update_user(id: uuid.UUID, body: UserUpdate, ctx: AuthContext = Depends(require_permissions("users:manage")),
                db: Session = Depends(get_tenant_db)) -> UserOut:
    user = service.update_user(db, ctx, id, display_name=body.display_name, is_active=body.is_active)
    return service.user_out(user)


@router.get("/users/{id}/sessions", response_model=list[SessionInfoOut])
def list_user_sessions(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("users:manage")),
                       db: Session = Depends(get_tenant_db)) -> list[SessionInfoOut]:
    return ext_service.admin_list_sessions(db, ctx, id)


@router.post("/users/{id}/sessions/revoke-all", status_code=204)
def revoke_all_user_sessions(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("users:manage")),
                             db: Session = Depends(get_tenant_db)) -> Response:
    ext_service.admin_revoke_all(db, ctx, id)
    return Response(status_code=204)
