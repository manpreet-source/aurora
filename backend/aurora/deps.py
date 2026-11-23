"""FastAPI dependencies shared by all modules.

Auth is pluggable so modules can be built/tested independently:
  * core_auth registers a resolver at import/install time:  deps.set_auth_resolver(fn)
  * tests override get_auth_context via app.dependency_overrides (see tests/conftest.py)
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .config import Settings
from .contracts.common import AuthContext
from .db import short_session
from .errors import Forbidden, Unauthorized

# resolver(request, db, settings) -> AuthContext | None ; raise Unauthorized/Forbidden for bad creds/CSRF
AuthResolver = Callable[[Request, Session, Settings], AuthContext | None]
_resolver: AuthResolver | None = None


def set_auth_resolver(fn: AuthResolver | None) -> None:
    global _resolver
    _resolver = fn


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    """Request-scoped, un-tenanted session: commits on success, rolls back on error.
    NOTE: do not use inside StreamingResponse generators; open your own `session_scope` there."""
    session: Session = short_session(request.app.state.session_factory)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_system_db(request: Request, db: Session = Depends(get_db)) -> Iterator[Session]:
    """Un-tenanted session for work that happens before a tenant is known (login, refresh, register, token resolution).
    With a separate system engine (AURORA_DATABASE_SYSTEM_URL, BYPASSRLS role) it is its own session on that engine;
    otherwise it is the request's get_db session (identical to the previous behaviour)."""
    factory = request.app.state.system_session_factory
    if factory is request.app.state.session_factory:
        yield db
        return
    session: Session = short_session(factory)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_auth_context(request: Request, db: Session = Depends(get_system_db)) -> AuthContext:
    if _resolver is None:
        raise Unauthorized("Authentication is not available", code="auth_unavailable")
    ctx = _resolver(request, db, request.app.state.settings)
    # End the auth transaction now: this session is request-scoped and (for SSE routes) stays open until the stream
    # ends, which would pin a DB transaction/write lock for the whole stream and starve the stream's own sessions.
    db.commit()
    if ctx is None:
        raise Unauthorized("Not authenticated")
    request.state.auth = ctx
    return ctx


def get_tenant_db(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)) -> Session:
    """Session with automatic tenant filtering/stamping. Use in every authenticated router."""
    db.info["tenant_id"] = ctx.tenant_id
    return db


def require_permissions(*perms: str) -> Callable[..., AuthContext]:
    """Dependency factory: all listed permissions required ('*' grants everything)."""

    def dep(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
        missing = [p for p in perms if not ctx.can(p)]
        if missing:
            raise Forbidden("Missing permission", details={"required": list(perms), "missing": missing},
                            code="permission_denied")
        return ctx

    return dep
