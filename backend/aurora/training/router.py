"""training routes (docs/CONTRACT.md, training table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.training import (
    CheckpointOut,
    CompareModelsIn,
    CompareModelsOut,
    DatasetCreate,
    DatasetOut,
    JobCreate,
    JobOut,
    JobState,
    ModelStage,
    ModelVersionOut,
    RegressionOut,
    RollbackOut,
    SplitDatasetIn,
    StageChangeIn,
    TrainerOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service as svc

router = APIRouter(tags=["training"])
_read = require_permissions("training:read")
_run = require_permissions("training:run")
_manage = require_permissions("training:manage")
P = "/training"


def _engine(request: Request) -> object | None:
    return getattr(request.app.state, "workflow_engine", None)


@router.get(f"{P}/trainers", response_model=list[TrainerOut])
def trainers(ctx: AuthContext = Depends(_read)) -> list[TrainerOut]:
    return svc.list_trainers()


@router.post(f"{P}/datasets", response_model=DatasetOut, status_code=201)
def create_dataset(body: DatasetCreate, ctx: AuthContext = Depends(_run),
                   db: Session = Depends(get_tenant_db)) -> DatasetOut:
    return svc.dataset_out(svc.create_dataset(db, ctx, body))


@router.get(f"{P}/datasets", response_model=Page[DatasetOut])
def list_datasets(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Page[DatasetOut]:
    rows, nxt = svc.list_datasets(db, ctx, limit=limit, cursor=cursor)
    return Page[DatasetOut](items=[svc.dataset_out(r) for r in rows], next_cursor=nxt)


@router.get(f"{P}/datasets/{{id}}", response_model=DatasetOut)
def get_dataset(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> DatasetOut:
    return svc.dataset_out(svc.get_dataset(db, ctx, id))


@router.post(f"{P}/datasets/{{id}}/split", response_model=DatasetOut)
def split_dataset(id: uuid.UUID, body: SplitDatasetIn, ctx: AuthContext = Depends(_run),
                  db: Session = Depends(get_tenant_db)) -> DatasetOut:
    return svc.dataset_out(svc.split_dataset(db, ctx, id, body))


@router.post(f"{P}/jobs", response_model=JobOut, status_code=202)
def create_job(body: JobCreate, request: Request, ctx: AuthContext = Depends(_run),
               db: Session = Depends(get_tenant_db)) -> JobOut:
    return svc.job_out(svc.create_job(db, ctx, body, _engine(request)))


@router.get(f"{P}/jobs", response_model=Page[JobOut])
def list_jobs(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, state: JobState | None = None,
              ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[JobOut]:
    rows, nxt = svc.list_jobs(db, ctx, limit=limit, cursor=cursor, state=state)
    return Page[JobOut](items=[svc.job_out(r) for r in rows], next_cursor=nxt)


@router.get(f"{P}/jobs/{{id}}", response_model=JobOut)
def get_job(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> JobOut:
    return svc.job_out(svc.get_job(db, ctx, id))


@router.get(f"{P}/jobs/{{id}}/checkpoints", response_model=list[CheckpointOut])
def checkpoints(id: uuid.UUID, ctx: AuthContext = Depends(_read),
                db: Session = Depends(get_tenant_db)) -> list[CheckpointOut]:
    return [svc.checkpoint_out(c) for c in svc.list_checkpoints(db, ctx, id)]


@router.post(f"{P}/jobs/{{id}}/cancel", response_model=JobOut)
def cancel_job(id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_run),
               db: Session = Depends(get_tenant_db)) -> JobOut:
    return svc.job_out(svc.cancel_job(db, ctx, id, _engine(request)))


@router.get(f"{P}/models", response_model=Page[ModelVersionOut])
def list_models(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, name: str | None = None,
                stage: ModelStage | None = None, ctx: AuthContext = Depends(_read),
                db: Session = Depends(get_tenant_db)) -> Page[ModelVersionOut]:
    rows, nxt = svc.list_models(db, ctx, limit=limit, cursor=cursor, name=name, stage=stage)
    return Page[ModelVersionOut](items=[svc.model_out(r) for r in rows], next_cursor=nxt)


@router.get(f"{P}/models/{{id}}", response_model=ModelVersionOut)
def get_model(id: uuid.UUID, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> ModelVersionOut:
    return svc.model_out(svc.get_model(db, ctx, id))


@router.post(f"{P}/models/{{id}}/stage", response_model=ModelVersionOut)
def stage(id: uuid.UUID, body: StageChangeIn, ctx: AuthContext = Depends(_manage),
          db: Session = Depends(get_tenant_db)) -> ModelVersionOut:
    return svc.model_out(svc.change_stage(db, ctx, id, body))


@router.post(f"{P}/models/{{id}}/compare", response_model=CompareModelsOut)
def compare(id: uuid.UUID, body: CompareModelsIn, ctx: AuthContext = Depends(_read),
            db: Session = Depends(get_tenant_db)) -> CompareModelsOut:
    return svc.compare_models(db, ctx, id, body)


@router.post(f"{P}/models/{{id}}/regression-test", response_model=RegressionOut)
def regression(id: uuid.UUID, ctx: AuthContext = Depends(_manage),
               db: Session = Depends(get_tenant_db)) -> RegressionOut:
    return svc.regression_test(db, ctx, id)


@router.post(f"{P}/models/{{id}}/rollback", response_model=RollbackOut)
def rollback(id: uuid.UUID, body: StageChangeIn, ctx: AuthContext = Depends(_manage),
             db: Session = Depends(get_tenant_db)) -> RollbackOut:
    return svc.rollback(db, ctx, id, body)
