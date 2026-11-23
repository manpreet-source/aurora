"""quantum routes (docs/CONTRACT.md, quantum table). Results are classical simulations, never hardware."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..contracts.common import AuthContext, Page
from ..contracts.quantum import (
    Circuit,
    CircuitCreate,
    CircuitOut,
    JobState,
    QuantumCapabilitiesOut,
    QuantumJobCreate,
    QuantumJobOut,
)
from ..contracts.tasks import TaskCreate
from ..deps import get_tenant_db, require_permissions
from ..errors import Conflict, ValidationFailed
from ..pagination import paginate
from . import service
from .models import QuantumCircuit, QuantumJob

router = APIRouter(tags=["quantum"])
_read = require_permissions("quantum:read")
_run = require_permissions("quantum:run")
_manage = require_permissions("quantum:manage")


@router.get("/quantum/capabilities", response_model=QuantumCapabilitiesOut)
def capabilities(ctx: AuthContext = Depends(_read)) -> QuantumCapabilitiesOut:
    return service.capabilities()


@router.post("/quantum/circuits", status_code=201, response_model=CircuitOut)
def create_circuit(body: CircuitCreate, ctx: AuthContext = Depends(_run),
                   db: Session = Depends(get_tenant_db)) -> CircuitOut:
    c = QuantumCircuit(tenant_id=ctx.tenant_id, name=body.name.strip(), description=body.description,
                       circuit=body.circuit.model_dump(mode="json"), created_by=ctx.user_id)
    db.add(c)
    db.flush()
    audit.record(db, ctx, "quantum.circuit.create", resource_type="quantum_circuit", resource_id=c.id,
                 details={"name": c.name, "qubits": body.circuit.num_qubits, "ops": len(body.circuit.ops)})
    return service.circuit_out(c)


@router.get("/quantum/circuits", response_model=Page[CircuitOut])
def list_circuits(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Page[CircuitOut]:
    rows, nxt = paginate(db, select(QuantumCircuit).where(QuantumCircuit.tenant_id == ctx.tenant_id),
                         QuantumCircuit, limit=limit, cursor=cursor)
    return Page[CircuitOut](items=[service.circuit_out(c) for c in rows], next_cursor=nxt)


@router.get("/quantum/circuits/{circuit_id}", response_model=CircuitOut)
def get_circuit(circuit_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                db: Session = Depends(get_tenant_db)) -> CircuitOut:
    return service.circuit_out(service.get_circuit(db, ctx, circuit_id))


@router.delete("/quantum/circuits/{circuit_id}", status_code=204)
def delete_circuit(circuit_id: uuid.UUID, ctx: AuthContext = Depends(_manage),
                   db: Session = Depends(get_tenant_db)) -> Response:
    c = service.get_circuit(db, ctx, circuit_id)
    audit.record(db, ctx, "quantum.circuit.delete", resource_type="quantum_circuit", resource_id=c.id,
                 details={"name": c.name})
    db.delete(c)
    return Response(status_code=204)


@router.post("/quantum/jobs", status_code=201, response_model=QuantumJobOut)
def submit_job(body: QuantumJobCreate, request: Request, ctx: AuthContext = Depends(_run),
               db: Session = Depends(get_tenant_db)) -> QuantumJobOut:
    if (body.circuit_id is None) == (body.circuit is None):
        raise ValidationFailed("provide exactly one of circuit_id or circuit")
    if body.circuit_id is not None:
        circ = Circuit.model_validate(service.get_circuit(db, ctx, body.circuit_id).circuit)
    else:
        circ = body.circuit  # type: ignore[assignment]
    service.resolve_backend(body.backend)  # 422 unknown / 503 unavailable before anything is stored
    j = QuantumJob(tenant_id=ctx.tenant_id, circuit_id=body.circuit_id, circuit=circ.model_dump(mode="json"),
                   state=JobState.queued.value, backend=body.backend, shots=body.shots, seed=body.seed,
                   return_statevector=body.return_statevector, created_by=ctx.user_id)
    db.add(j)
    db.flush()
    audit.record(db, ctx, "quantum.job.submit", resource_type="quantum_job", resource_id=j.id,
                 details={"backend": j.backend, "qubits": circ.num_qubits, "ops": len(circ.ops), "shots": j.shots,
                          "seed": j.seed})
    if service.is_small(circ) or not _submit_task(request, db, ctx, j):
        service.execute_job(j)
        audit.record(db, ctx, "quantum.job.finish", resource_type="quantum_job", resource_id=j.id,
                     outcome="success" if j.state == "succeeded" else "failure",
                     details={"state": j.state, "error": (j.error or "")[:200]})
    db.flush()
    return service.job_out(j)


def _submit_task(request: Request, db: Session, ctx: AuthContext, j: QuantumJob) -> bool:
    """Queue a durable `quantum.run` task for a large circuit; False = task engine unavailable (caller runs inline)."""
    try:
        from ..tasks import kinds as task_kinds
        from ..tasks import service as tasks_service
    except ImportError:
        return False
    if task_kinds.get_kind("quantum.run") is None or not ctx.can("tasks:create"):
        return False
    t = tasks_service.submit(db, ctx, TaskCreate(kind="quantum.run", title=f"Quantum job seed={j.seed}",
                                                 input={"job_id": str(j.id)}),
                             getattr(request.app.state, "workflow_engine", None))
    j.task_id = t.id
    return True


@router.get("/quantum/jobs", response_model=Page[QuantumJobOut])
def list_jobs(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, state: JobState | None = None,
              ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[QuantumJobOut]:
    stmt = select(QuantumJob).where(QuantumJob.tenant_id == ctx.tenant_id)
    if state:
        stmt = stmt.where(QuantumJob.state == state.value)
    rows, nxt = paginate(db, stmt, QuantumJob, limit=limit, cursor=cursor)
    return Page[QuantumJobOut](items=[service.job_out(j) for j in rows], next_cursor=nxt)


@router.get("/quantum/jobs/{job_id}", response_model=QuantumJobOut)
def get_job(job_id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> QuantumJobOut:
    return service.job_out(service.get_job(db, ctx, job_id))


@router.post("/quantum/jobs/{job_id}/cancel", response_model=QuantumJobOut)
def cancel_job(job_id: uuid.UUID, ctx: AuthContext = Depends(_run), db: Session = Depends(get_tenant_db)) -> QuantumJobOut:
    j = service.get_job(db, ctx, job_id)
    if j.state not in service.ACTIVE:
        raise Conflict(f"job is {j.state}; only queued/running jobs can be cancelled")
    j.state, j.error = JobState.cancelled.value, "cancelled"
    from ..clock import utcnow

    j.finished_at = utcnow()
    audit.record(db, ctx, "quantum.job.cancel", resource_type="quantum_job", resource_id=j.id)
    db.flush()
    return service.job_out(j)
