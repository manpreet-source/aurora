"""Lazy, layer-safe access to security / budgets / compute services (all optional at import time).

A *missing* service module (not loaded) is logged and skipped; a service that *denies* (AppError) always propagates.
Tests replace `_load` to inject fakes.
"""

from __future__ import annotations

import importlib
import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..contracts.security import StopScope

log = logging.getLogger("aurora.tasks.gates")
_warned: set[str] = set()


def _load(name: str) -> Any | None:
    try:
        return importlib.import_module(f"aurora.{name}.service")
    except ModuleNotFoundError as exc:
        if exc.name and f"aurora.{name}" in exc.name:
            if name not in _warned:
                _warned.add(name)
                log.warning("tasks: aurora.%s.service is not available; its gate is skipped", name)
            return None
        raise


def assert_not_stopped(db: Session, ctx: AuthContext) -> None:
    svc = _load("security")
    if svc is not None:
        svc.assert_not_stopped(db, ctx, StopScope.tasks)


def is_stopped(db: Session, ctx: AuthContext) -> bool:
    from ..errors import SystemStopped

    try:
        assert_not_stopped(db, ctx)
    except SystemStopped:
        return True
    return False


def require_allowed(db: Session, ctx: AuthContext, action: str, resource: str | None = None,
                    context: dict[str, Any] | None = None) -> None:
    svc = _load("security")
    if svc is not None:
        svc.require_allowed(db, ctx, action, resource, context)


def guard_text(db: Session, ctx: AuthContext, text: str, source: str) -> None:
    svc = _load("security")
    if svc is not None:
        svc.guard_text(db, ctx, text, source)


def check_budget(db: Session, ctx: AuthContext, task_id: uuid.UUID) -> None:
    svc = _load("budgets")
    if svc is not None:
        svc.check(db, ctx, task_id=task_id)


def acquire_lease(db: Session, ctx: AuthContext, owner: str) -> tuple[bool, Any]:
    """(slot_available, lease). Without a compute module there is no limit: (True, None)."""
    svc = _load("compute")
    if svc is None or not hasattr(svc, "acquire_lease"):
        return True, None
    lease = svc.acquire_lease(db, ctx, owner)
    return lease is not None, lease


def release_lease(db: Session, ctx: AuthContext, lease: Any) -> None:
    svc = _load("compute")
    if svc is not None and lease is not None and hasattr(svc, "release_lease"):
        svc.release_lease(db, ctx, lease)
