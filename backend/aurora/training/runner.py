"""Executes a training job inside the `training.run` task. No DB session is held while training (SQLite writes are
serialised); each checkpoint / state change uses a short session. Generated models never leave the registry."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.intelligence import Cancelled, ExecutionContext
from ..contracts.training import JobState
from . import service as svc
from .models import TrainingCheckpoint, TrainingDataset, TrainingJob


def _finish(emit: Any, auth: Any, job_id: uuid.UUID, state: JobState, **fields: Any) -> None:
    with emit.session() as db:
        j = db.execute(select(TrainingJob).where(TrainingJob.id == job_id, TrainingJob.tenant_id == auth.tenant_id)
                       ).scalar_one()
        if j.state == JobState.cancelled.value and state != JobState.cancelled:
            return  # a user cancel wins over a late result
        j.state, j.finished_at = state.value, utcnow()
        for k, v in fields.items():
            setattr(j, k, v)
        audit.record(db, auth, f"training.job.{state.value}", resource_type="training_job", resource_id=job_id,
                     details={"error": fields.get("error"), "model_id": str(fields.get("model_id") or "") or None})


def execute_job(ctx: ExecutionContext, emit: Any, job_id: uuid.UUID) -> dict[str, Any]:
    auth = ctx.auth
    with emit.session() as db:
        j = db.execute(select(TrainingJob).where(TrainingJob.id == job_id, TrainingJob.tenant_id == auth.tenant_id)
                       ).scalar_one_or_none()
        if j is None:
            raise LookupError("training job not found")
        if j.state == JobState.cancelled.value:
            return {"job_id": str(job_id), "state": "cancelled"}
        ds = db.execute(select(TrainingDataset).where(TrainingDataset.id == j.dataset_id,
                                                      TrainingDataset.tenant_id == auth.tenant_id)).scalar_one()
        trainer_name, config = j.trainer, dict(j.config)
        j.state = JobState.running.value
        report = svc.leakage_check_splits(db, auth, ds)  # re-verified right before training
        parts = svc.split_items(ds)
        if not report.ok:
            msg = f"leakage check failed before training ({len(report.findings)} findings)"
        else:
            msg = ""
    if msg:
        _finish(emit, auth, job_id, JobState.failed, error=msg)
        raise RuntimeError(msg)
    try:
        trainer = svc.get_trainer(trainer_name)

        def on_epoch(epoch: int, metrics: dict[str, float], data: bytes) -> None:
            ctx.check()
            with emit.session() as db:
                oid, sha = svc.store_bytes(db, auth.tenant_id, f"job-{job_id}-epoch-{epoch}.npz", data, auth.user_id)
                db.add(TrainingCheckpoint(tenant_id=auth.tenant_id, job_id=job_id, epoch=epoch, metrics=metrics,
                                          object_id=oid, sha256=sha))
            emit.progress(min(0.95, epoch / max(1, int(config.get("epochs", epoch)))), f"epoch {epoch}")

        res = trainer.train(parts["train"], parts["validation"], parts["test"], config, on_epoch=on_epoch,
                            cancel=ctx.cancel)
        metrics = {**res.metrics, "epochs_run": res.epochs_run, "dataset_sha256": ds.sha256}
        with emit.session() as db:
            j = db.execute(select(TrainingJob).where(TrainingJob.id == job_id)).scalar_one()
            if j.state == JobState.cancelled.value:
                return {"job_id": str(job_id), "state": "cancelled"}
            m = svc.register_model(db, auth.tenant_id, j, res.model_bytes, metrics)
            model_id = m.id
        _finish(emit, auth, job_id, JobState.succeeded, metrics=metrics, model_id=model_id, simulated=res.simulated)
        return {"job_id": str(job_id), "state": "succeeded", "model_id": str(model_id), "simulated": res.simulated,
                "test_accuracy": metrics["test"]["accuracy"]}
    except Cancelled:
        _finish(emit, auth, job_id, JobState.cancelled)
        raise
    except Exception as exc:
        _finish(emit, auth, job_id, JobState.failed, error=f"{type(exc).__name__}: {exc}"[:2000])
        raise
