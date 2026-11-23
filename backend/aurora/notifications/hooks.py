"""Registers the NotificationSink service and subscribes to registry events."""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from fastapi import FastAPI
from sqlalchemy import event
from sqlalchemy.orm import Session

from .. import registry
from ..config import Settings
from ..contracts.protocols import EVENTS, SERVICE_NOTIFICATIONS
from ..db import session_scope
from . import mapping, service

log = logging.getLogger("aurora.notifications")
_app: FastAPI | None = None  # latest app instance (handlers are process-global, so they resolve it lazily)


def _settings() -> Settings:
    assert _app is not None  # nosec B101 - internal invariant / type narrowing, not a security control
    return _app.state.settings  # type: ignore[no-any-return]


class _Local(threading.local):
    open_roots = 0  # root session transactions currently open in this thread
    committed = False  # one of them committed since the counter last returned to 0
    draining = False
    pending: list[tuple[str, dict[str, Any]]]

    def __init__(self) -> None:
        self.pending = []


_tls = _Local()


def _deliver(name: str, payload: dict[str, Any]) -> None:
    app = _app
    if app is None:
        return
    env = mapping.from_event(name, payload)
    if env is None:
        return
    try:
        tenant_id = uuid.UUID(str(payload["tenant_id"]))
        with session_scope(app.state.session_factory, tenant_id=tenant_id) as db:
            service.notify(db, tenant_id, env, settings=_settings())
    except Exception:  # noqa: BLE001 - never into the producer
        log.exception("notification for %s failed", name)


def on_event(name: str, payload: dict[str, Any]) -> None:
    """Delivery needs its own write session; on SQLite that would deadlock against the producer's open write
    transaction. So while a transaction is open in this thread the event is queued and delivered right after that
    transaction commits (and dropped if it rolls back, since the event it announces never happened)."""
    if _tls.open_roots > 0 and not _tls.draining:
        _tls.pending.append((name, payload))
        return
    _deliver(name, payload)


def _on_txn_create(session: Session, transaction: Any) -> None:
    if transaction.parent is None and not _tls.draining:
        _tls.open_roots += 1


def _on_commit(session: Session) -> None:
    if not _tls.draining:
        _tls.committed = True


def _on_txn_end(session: Session, transaction: Any) -> None:
    if transaction.parent is not None or _tls.draining:
        return
    _tls.open_roots = max(0, _tls.open_roots - 1)
    if _tls.open_roots:
        return
    batch, _tls.pending = _tls.pending, []
    committed, _tls.committed = _tls.committed, False
    if not batch or not committed:
        return
    _tls.draining = True
    try:
        for name, payload in batch:
            _deliver(name, payload)
    finally:
        _tls.draining = False


_listeners_installed = False


def _install_listeners() -> None:
    global _listeners_installed
    if _listeners_installed:
        return
    _listeners_installed = True
    event.listen(Session, "after_transaction_create", _on_txn_create)
    event.listen(Session, "after_commit", _on_commit)
    event.listen(Session, "after_transaction_end", _on_txn_end)


def install(app: FastAPI) -> None:
    global _app
    _app = app
    _install_listeners()
    registry.register_service(SERVICE_NOTIFICATIONS, service.Sink(_settings))
    for ev in EVENTS:
        registry.subscribe(ev, on_event)
