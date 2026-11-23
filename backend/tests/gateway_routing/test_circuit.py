from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from aurora.contracts.gateway import CircuitState
from aurora.gateway_routing import circuit

T, P = uuid.uuid4(), uuid.uuid4()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    monkeypatch.setattr(circuit, "_now", lambda: now[0])
    return now


def test_opens_after_three_failures_then_half_open_single_probe(clock: list[datetime]) -> None:
    for _ in range(2):
        circuit.record_failure(None, T, P, "x")
    assert circuit.acquire(None, T, P) and circuit.snapshot(None, T, P).state == CircuitState.closed
    circuit.record_failure(None, T, P, "x")
    b = circuit.snapshot(None, T, P)
    assert b.state == CircuitState.open and b.consecutive_failures == 3
    assert circuit.is_open(None, T, P) and not circuit.acquire(None, T, P)
    clock[0] += timedelta(seconds=31)
    assert not circuit.is_open(None, T, P)  # cool-down elapsed: a probe would be admitted
    assert circuit.acquire(None, T, P)  # the probe
    assert circuit.snapshot(None, T, P).state == CircuitState.half_open
    assert not circuit.acquire(None, T, P)  # only ONE probe in flight


def test_probe_failure_reopens_and_success_closes(clock: list[datetime]) -> None:
    for _ in range(3):
        circuit.record_failure(None, T, P, "x")
    clock[0] += timedelta(seconds=31)
    assert circuit.acquire(None, T, P)
    circuit.record_failure(None, T, P, "still down")
    b = circuit.snapshot(None, T, P)
    assert b.state == CircuitState.open and b.next_probe_at == clock[0] + timedelta(seconds=30)
    clock[0] += timedelta(seconds=31)
    assert circuit.acquire(None, T, P)
    circuit.record_success(None, T, P)
    b = circuit.snapshot(None, T, P)
    assert b.state == CircuitState.closed and b.consecutive_failures == 0 and b.opened_at is None


def test_released_probe_allows_next_probe(clock: list[datetime]) -> None:
    for _ in range(3):
        circuit.record_failure(None, T, P, "x")
    clock[0] += timedelta(seconds=31)
    assert circuit.acquire(None, T, P)
    circuit.release_probe(T, P)
    assert circuit.acquire(None, T, P)


def test_success_resets_failure_count() -> None:
    circuit.record_failure(None, T, P, "x")
    circuit.record_failure(None, T, P, "x")
    circuit.record_success(None, T, P)
    circuit.record_failure(None, T, P, "x")
    assert circuit.snapshot(None, T, P).state == CircuitState.closed


def test_state_is_persisted_and_reloaded(db, tenant_a) -> None:  # type: ignore[no-untyped-def]
    pid = uuid.uuid4()
    for _ in range(3):
        circuit.record_failure(db, tenant_a, pid, "persist me")
    db.commit()
    circuit.reset_all()  # simulate restart
    b = circuit.snapshot(db, tenant_a, pid)
    assert b.state == CircuitState.open and b.last_error == "persist me"
