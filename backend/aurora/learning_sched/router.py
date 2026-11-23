"""learning_sched routes (docs/CONTRACT.md, learning_sched table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..contracts.common import AuthContext, Page
from ..contracts.learning_sched import (
    JobCreate,
    JobOut,
    JobRunOut,
    JobUpdate,
    RunStatus,
    SchedulerStatusOut,
    WorkflowDefOut,
)
from ..deps import get_tenant_db, require_permissions
from ..errors import ValidationFailed
from ..pagination import paginate
from . import service, workflows
from .models import LearningJob, LearningJobRun

router = APIRouter(tags=["learning_sched"])
_read = require_permissions("learning:read")
_manage = require_permissions("learning:manage")
_run = require_permissions("learning:run")


@router.get("/learning/jobs", response_model=list[JobOut])
def list_jobs(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[JobOut]:
    rows = db.execute(select(LearningJob).where(LearningJob.tenant_id == ctx.tenant_id,
                                                LearningJob.deleted_at.is_(None))
                      .order_by(LearningJob.created_at, LearningJob.id)).scalars()
    return [service.job_out(j) for j in rows]


@router.post("/learning/jobs", response_model=JobOut, status_code=201)
def create_job(body: JobCreate, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> JobOut:
    return service.create_job(db, ctx, body)


# static paths before parametrised ones
@router.get("/learning/runs", response_model=Page[JobRunOut])
def list_runs(limit: int | None = Query(default=None, ge=1, le=200), cursor: str | None = None,
              status: str | None = None, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> Page[JobRunOut]:
    stmt = select(LearningJobRun).where(LearningJobRun.tenant_id == ctx.tenant_id)
    if status:
        if status not in {s.value for s in RunStatus}:
            raise ValidationFailed("Unknown status filter", details={"field": "status"})
        stmt = stmt.where(LearningJobRun.status == status)
    service.reconcile_tenant(db, ctx.tenant_id)
    db.commit()
    rows, nxt = paginate(db, stmt, LearningJobRun, limit=limit, cursor=cursor)
    return Page[JobRunOut](items=[service.run_out(r) for r in rows], next_cursor=nxt)


@router.get("/learning/workflows", response_model=list[WorkflowDefOut])
def list_workflows(ctx: AuthContext = Depends(_read)) -> list[WorkflowDefOut]:
    return workflows.definitions()


@router.get("/learning/scheduler", response_model=SchedulerStatusOut)
def scheduler_status(request: Request, ctx: AuthContext = Depends(_read),
                     db: Session = Depends(get_tenant_db)) -> SchedulerStatusOut:
    sched = getattr(request.app.state, "learning_scheduler", None)
    total, active, due = service.counts(db, ctx.tenant_id, utcnow())
    return SchedulerStatusOut(running=bool(sched and sched.running), last_tick_at=sched.last_tick_at if sched else None,
                              tick_seconds=sched.tick_seconds if sched else 0.0, jobs_total=total, jobs_active=active,
                              jobs_due=due)


@router.get("/learning/jobs/{id}", response_model=JobOut)
def get_job(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> JobOut:
    return service.job_out(service.get_job(db, ctx, id))


@router.patch("/learning/jobs/{id}", response_model=JobOut)
def update_job(id: uuid.UUID, body: JobUpdate, ctx: AuthContext = Depends(_manage),
               db: Session = Depends(get_tenant_db)) -> JobOut:
    return service.update_job(db, ctx, id, body)


@router.delete("/learning/jobs/{id}", status_code=204)
def delete_job(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_job(db, ctx, id)
    return Response(status_code=204)


@router.post("/learning/jobs/{id}/pause", response_model=JobOut)
def pause_job(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> JobOut:
    return service.pause_job(db, ctx, id)


@router.post("/learning/jobs/{id}/resume", response_model=JobOut)
def resume_job(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> JobOut:
    return service.resume_job(db, ctx, id)


@router.post("/learning/jobs/{id}/run-now", response_model=JobRunOut, status_code=202)
def run_job_now(id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_run),
                db: Session = Depends(get_tenant_db)) -> JobRunOut:
    return service.run_now(db, ctx, id, getattr(request.app.state, "workflow_engine", None))


@router.get("/learning/jobs/{id}/runs", response_model=Page[JobRunOut])
def job_runs(id: uuid.UUID, limit: int | None = Query(default=None, ge=1, le=200), cursor: str | None = None,
             ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[JobRunOut]:
    j = service.get_job(db, ctx, id)  # 404 for unknown / other tenant
    service.reconcile_tenant(db, ctx.tenant_id)
    db.commit()
    stmt = select(LearningJobRun).where(LearningJobRun.job_id == j.id, LearningJobRun.tenant_id == ctx.tenant_id)
    rows, nxt = paginate(db, stmt, LearningJobRun, limit=limit, cursor=cursor)
    return Page[JobRunOut](items=[service.run_out(r) for r in rows], next_cursor=nxt)
