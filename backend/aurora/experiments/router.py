"""Experiment routes (mounted at /api/v1). Static paths are declared before /{id}."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.experiments import (
    CompleteIn,
    DatasetCreate,
    DatasetOut,
    DatasetVersionCreate,
    DatasetVersionOut,
    ExperimentCreate,
    ExperimentOut,
    ExperimentUpdate,
    ProgressOut,
    ReproduceOut,
    ReproductionCheckOut,
    RunCreate,
    RunOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(prefix="/experiments", tags=["experiments"])
_read = require_permissions("experiments:read")
_write = require_permissions("experiments:write")
_run = require_permissions("experiments:run")


def _engine(request: Request) -> object | None:
    return getattr(request.app.state, "workflow_engine", None)


@router.post("", response_model=ExperimentOut, status_code=201)
def create(body: ExperimentCreate, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> ExperimentOut:
    return service.create(db, ctx, body)


@router.get("", response_model=Page[ExperimentOut])
def list_experiments(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                     q: str | None = Query(None, max_length=200), ctx: AuthContext = Depends(_read),
                     db: Session = Depends(get_tenant_db)) -> Page[ExperimentOut]:
    items, nxt = service.list_experiments(db, ctx, limit=limit, cursor=cursor, status=status, q=q)
    return Page[ExperimentOut](items=items, next_cursor=nxt)


@router.get("/progress", response_model=ProgressOut)
def progress(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ProgressOut:
    return service.progress(db, ctx)


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[DatasetOut]:
    return service.list_datasets(db, ctx)


@router.post("/datasets", response_model=DatasetOut, status_code=201)
def create_dataset(body: DatasetCreate, ctx: AuthContext = Depends(_write),
                   db: Session = Depends(get_tenant_db)) -> DatasetOut:
    return service.create_dataset(db, ctx, body)


@router.get("/datasets/{dataset_id}/versions", response_model=list[DatasetVersionOut])
def list_versions(dataset_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> list[DatasetVersionOut]:
    return service.list_versions(db, ctx, dataset_id)


@router.post("/datasets/{dataset_id}/versions", response_model=DatasetVersionOut, status_code=201)
def add_version(dataset_id: uuid.UUID, body: DatasetVersionCreate, ctx: AuthContext = Depends(_write),
                db: Session = Depends(get_tenant_db)) -> DatasetVersionOut:
    return service.add_version(db, ctx, dataset_id, body)


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> RunOut:
    return service.get_run(db, ctx, run_id)


@router.get("/runs/{run_id}/reproduction", response_model=ReproductionCheckOut)
def reproduction(run_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> ReproductionCheckOut:
    return service.reproduction_check(db, ctx, run_id)


@router.get("/{experiment_id}", response_model=ExperimentOut)
def get_experiment(experiment_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> ExperimentOut:
    return service.get(db, ctx, experiment_id)


@router.patch("/{experiment_id}", response_model=ExperimentOut)
def update(experiment_id: uuid.UUID, body: ExperimentUpdate, ctx: AuthContext = Depends(_write),
           db: Session = Depends(get_tenant_db)) -> ExperimentOut:
    return service.update(db, ctx, experiment_id, body)


@router.post("/{experiment_id}/runs", response_model=RunOut, status_code=202)
def start_run(experiment_id: uuid.UUID, body: RunCreate, request: Request, ctx: AuthContext = Depends(_run),
              db: Session = Depends(get_tenant_db)) -> JSONResponse:
    out = service.start_run(db, ctx, experiment_id, body, _engine(request))
    return JSONResponse(status_code=202, content=out.model_dump(mode="json"))


@router.get("/{experiment_id}/runs", response_model=list[RunOut])
def list_runs(experiment_id: uuid.UUID, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> list[RunOut]:
    return service.list_runs(db, ctx, experiment_id)


@router.post("/{experiment_id}/complete", response_model=ExperimentOut)
def complete(experiment_id: uuid.UUID, body: CompleteIn, ctx: AuthContext = Depends(_run),
             db: Session = Depends(get_tenant_db)) -> ExperimentOut:
    return service.complete(db, ctx, experiment_id, body)


@router.post("/{experiment_id}/reproduce", response_model=ReproduceOut, status_code=202)
def reproduce(experiment_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_run),
              db: Session = Depends(get_tenant_db)) -> JSONResponse:
    out = service.reproduce(db, ctx, experiment_id, _engine(request))
    return JSONResponse(status_code=202, content=out.model_dump(mode="json"))
