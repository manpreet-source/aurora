"""Per-(tenant, provider) circuit breaker: N consecutive failures -> open for 30 s -> half-open single probe.

State is authoritative in memory (thread-safe) and persisted to `gateway_circuit` on every transition so it
survives restarts and is visible through the API. On a cold start the persisted row is loaded lazily; an
in-flight probe is never persisted (a restart simply allows a fresh probe).
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from aurora.clock import utcnow
from aurora.contracts.gateway import CircuitState
from aurora.db import tenant_filter

from .models import CircuitRow

FAILURE_THRESHOLD = 3
OPEN_SECONDS = 30.0


@dataclass
class Breaker:
    state: CircuitState = CircuitState.closed
    consecutive_failures: int = 0
    opened_at: datetime | None = None
    next_probe_at: datetime | None = None
    last_error: str | None = None
    probe_in_flight: bool = False
    loaded: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


_registry: dict[tuple[uuid.UUID, uuid.UUID], Breaker] = {}
_registry_lock = threading.Lock()


def _now() -> datetime:
    return utcnow()


def reset_all() -> None:
    """Drop in-memory state (tests)."""
    with _registry_lock:
        _registry.clear()


def _get(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> Breaker:
    key = (tenant_id, provider_id)
    with _registry_lock:
        b = _registry.setdefault(key, Breaker())
    if not b.loaded and db is not None:
        with b.lock:
            if not b.loaded:
                row = db.execute(tenant_filter(select(CircuitRow).where(CircuitRow.provider_id == provider_id),
                                               CircuitRow, tenant_id)).scalar_one_or_none()
                if row is not None:
                    b.state = CircuitState(row.state)
                    b.consecutive_failures = row.consecutive_failures
                    b.opened_at, b.next_probe_at, b.last_error = row.opened_at, row.next_probe_at, row.last_error
                b.loaded = True
    return b


def _persist(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID, b: Breaker) -> None:
    if db is None:
        return
    row = db.execute(tenant_filter(select(CircuitRow).where(CircuitRow.provider_id == provider_id),
                                   CircuitRow, tenant_id)).scalar_one_or_none()
    if row is None:
        row = CircuitRow(tenant_id=tenant_id, provider_id=provider_id)
        db.add(row)
    row.state = b.state.value
    row.consecutive_failures = b.consecutive_failures
    row.opened_at, row.next_probe_at, row.last_error = b.opened_at, b.next_probe_at, b.last_error
    db.flush()


def snapshot(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> Breaker:
    """Current state (an open circuit whose cool-down elapsed is reported as open until a probe is admitted)."""
    return _get(db, tenant_id, provider_id)


def is_open(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> bool:
    """Non-mutating: would a call be refused right now? (used for routing decisions)"""
    b = _get(db, tenant_id, provider_id)
    with b.lock:
        if b.state == CircuitState.closed:
            return False
        if b.state == CircuitState.open:
            return b.next_probe_at is not None and _now() < b.next_probe_at
        return b.probe_in_flight


def acquire(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> bool:
    """Admit a call. closed -> yes; open past cool-down -> becomes half-open and admits ONE probe; else no."""
    b = _get(db, tenant_id, provider_id)
    with b.lock:
        if b.state == CircuitState.closed:
            return True
        if b.state == CircuitState.open:
            if b.next_probe_at is None or _now() < b.next_probe_at:
                return False
            b.state, b.probe_in_flight = CircuitState.half_open, True
            _persist(db, tenant_id, provider_id, b)
            return True
        if b.probe_in_flight:
            return False
        b.probe_in_flight = True
        return True


def record_success(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> None:
    b = _get(db, tenant_id, provider_id)
    with b.lock:
        changed = b.state != CircuitState.closed or b.consecutive_failures != 0
        b.state, b.consecutive_failures, b.probe_in_flight = CircuitState.closed, 0, False
        b.opened_at = b.next_probe_at = None
        if changed:
            _persist(db, tenant_id, provider_id, b)


def record_failure(db: Session | None, tenant_id: uuid.UUID, provider_id: uuid.UUID, error: str) -> None:
    b = _get(db, tenant_id, provider_id)
    with b.lock:
        b.consecutive_failures += 1
        b.last_error = error[:300]
        probing = b.state == CircuitState.half_open
        b.probe_in_flight = False
        if probing or b.consecutive_failures >= FAILURE_THRESHOLD:
            now = _now()
            b.state, b.opened_at = CircuitState.open, now
            b.next_probe_at = now + timedelta(seconds=OPEN_SECONDS)
        _persist(db, tenant_id, provider_id, b)


def release_probe(tenant_id: uuid.UUID, provider_id: uuid.UUID) -> None:
    """A probe ended without a verdict (client abort): allow the next probe, do not change the failure count."""
    b = _get(None, tenant_id, provider_id)
    with b.lock:
        b.probe_in_flight = False
