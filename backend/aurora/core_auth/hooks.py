"""core_auth hooks: register the auth resolver; bootstrap the first admin from env on startup."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from pydantic import EmailStr, TypeAdapter, ValidationError

from .. import deps
from ..db import session_scope
from . import service
from .config import BootstrapSettings

log = logging.getLogger("aurora.core_auth")
MIN_PASSWORD = 10


def install(app: FastAPI) -> None:
    deps.set_auth_resolver(service.resolve_request)


def housekeeping(app: FastAPI) -> None:
    """Prune expired auth sessions/tokens and idempotency records. Failures are logged, never fatal."""
    from .. import idempotency
    try:
        with session_scope(app.state.system_session_factory) as db:
            auth = service.prune_expired(db)
            idem = idempotency.prune_expired(db)
        log.info("housekeeping: pruned %s, idempotency_records=%d", auth, idem)
    except Exception:  # noqa: BLE001
        log.exception("housekeeping failed")


def on_startup(app: FastAPI) -> None:
    housekeeping(app)
    run_bootstrap(app, BootstrapSettings(  # type: ignore[call-arg]  # pydantic-settings accepts _env_file at init; absent from mypy signature
        _env_file=None if app.state.settings.env == "test" else (".env", "../.env")))


def run_bootstrap(app: FastAPI, cfg: BootstrapSettings) -> bool:
    """Returns True when an admin was created. Misconfiguration is logged as an error, never silently ignored."""
    if not (cfg.email or cfg.password):
        return False
    if not cfg.configured:
        log.error("first-admin bootstrap skipped: both AURORA_BOOTSTRAP_ADMIN_EMAIL and _PASSWORD are required")
        return False
    email, password = str(cfg.email), cfg.password.get_secret_value() if cfg.password else ""
    try:
        TypeAdapter(EmailStr).validate_python(email)
    except ValidationError:
        log.error("first-admin bootstrap skipped: AURORA_BOOTSTRAP_ADMIN_EMAIL is not a valid email")
        return False
    if len(password) < MIN_PASSWORD:
        log.error("first-admin bootstrap skipped: password shorter than %d characters", MIN_PASSWORD)
        return False
    with session_scope(app.state.system_session_factory) as db:
        user = service.bootstrap_admin(db, email=email, password=password, display_name=cfg.name,
                                       tenant_name=cfg.tenant)
    if user is None:
        log.info("first-admin bootstrap not needed: users already exist")
        return False
    log.warning("first admin created from environment (email=%s); remove the bootstrap password from the "
                "environment", user.email)
    return True
