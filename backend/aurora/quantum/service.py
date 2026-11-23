"""Circuit/job store and job execution. Every result is a classical simulation (mode="simulation")."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..contracts.common import AuthContext, Availability
from ..contracts.protocols import PLUGIN_QUANTUM_BACKEND
from ..contracts.quantum import (
    ALL_GATES,
    Circuit,
    CircuitOut,
    JobState,
    QuantumCapabilitiesOut,
    QuantumJobOut,
    QuantumResult,
)
from ..errors import NotFound, Unavailable, ValidationFailed
from ..registry import get_plugin, list_plugins
from .models import QuantumCircuit, QuantumJob

SYNC_MAX_QUBITS = 12
SYNC_MAX_OPS = 500
ACTIVE = (JobState.queued.value, JobState.running.value)


def capabilities() -> QuantumCapabilitiesOut:
    backends: dict[str, Availability] = {}
    for name, b in list_plugins(PLUGIN_QUANTUM_BACKEND).items():
        try:
            backends[name] = b.availability()
        except Exception:  # noqa: BLE001
            backends[name] = Availability.unavailable
    return QuantumCapabilitiesOut(gates=sorted(ALL_GATES), backends=backends)


def circuit_out(c: QuantumCircuit) -> CircuitOut:
    return CircuitOut(id=c.id, name=c.name, circuit=Circuit.model_validate(c.circuit), description=c.description,
                      created_by=c.created_by, created_at=c.created_at)


def job_out(j: QuantumJob) -> QuantumJobOut:
    return QuantumJobOut(id=j.id, circuit_id=j.circuit_id, state=JobState(j.state), backend=j.backend, shots=j.shots,
                         seed=j.seed, result=QuantumResult.model_validate(j.result) if j.result else None,
                         error=j.error, task_id=j.task_id, created_by=j.created_by, created_at=j.created_at,
                         finished_at=j.finished_at)


def get_circuit(db: Session, ctx: AuthContext, cid: uuid.UUID) -> QuantumCircuit:
    c = db.execute(select(QuantumCircuit).where(QuantumCircuit.id == cid,
                                                QuantumCircuit.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if c is None:
        raise NotFound("circuit not found")
    return c


def get_job(db: Session, ctx: AuthContext, jid: uuid.UUID) -> QuantumJob:
    j = db.execute(select(QuantumJob).where(QuantumJob.id == jid,
                                            QuantumJob.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if j is None:
        raise NotFound("job not found")
    return j


def resolve_backend(name: str):  # noqa: ANN201
    b = get_plugin(PLUGIN_QUANTUM_BACKEND, name)
    if b is None:
        raise ValidationFailed(f"unknown quantum backend {name!r}",
                               details={"available": sorted(list_plugins(PLUGIN_QUANTUM_BACKEND))})
    if b.availability() in (Availability.unavailable, Availability.not_configured):
        raise Unavailable(f"quantum backend {name!r} is {b.availability().value}", code="unavailable")
    return b


def is_small(c: Circuit) -> bool:
    return c.num_qubits <= SYNC_MAX_QUBITS and len(c.ops) <= SYNC_MAX_OPS


def execute_job(j: QuantumJob) -> None:
    """Run a queued/running job in place. Never raises; failures are recorded on the job."""
    if j.state not in ACTIVE:
        return
    j.state = JobState.running.value
    try:
        b = resolve_backend(j.backend)
        res = b.run(Circuit.model_validate(j.circuit), shots=j.shots, seed=j.seed,
                    return_statevector=j.return_statevector)
        j.result = res.model_dump(mode="json")
        j.state = JobState.succeeded.value
    except Exception as exc:  # noqa: BLE001
        j.state, j.error = JobState.failed.value, f"{type(exc).__name__}: {exc}"[:500]
    j.finished_at = utcnow()
