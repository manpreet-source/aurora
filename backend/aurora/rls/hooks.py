"""Register the tenant binding with aurora.db only when settings.rls_enabled (and it only fires on PostgreSQL)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI

from .. import db
from .binding import apply_tenant_setting


def install(app: FastAPI) -> None:
    settings = app.state.settings
    app.state.rls_binding_enabled = bool(settings.rls_enabled)
    if settings.rls_enabled:
        def _bind(conn: Any, tid: uuid.UUID) -> None:
            apply_tenant_setting(conn, tid)

        db.set_tenant_binding(_bind)
