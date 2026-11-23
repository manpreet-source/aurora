"""training service: datasets, jobs, checkpoints, model registry. All DB access lives here.

Safety: nothing here touches gateway/provider models. `active` is a registry pointer that needs a bound approval
(`training.promote`, single use, bound to model id + stage). Dataset text is data, never instructions.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext, Availability
from ..contracts.learning_validation import DatasetItem, LeakageIn, LeakageReport, SplitIn
from ..contracts.object_storage import Namespace
from ..contracts.protocols import PLUGIN_TRAINER, TrainerPlugin
from ..contracts.security import ScanVerdict
from ..contracts.tasks import TaskCreate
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
from ..errors import AppError, Conflict, NotFound, Unavailable, ValidationFailed
from ..learning_validation import service as lv
from ..pagination import paginate
from ..registry import get_service, list_plugins
from ..security import service as security
from ..tasks import service as tasks_service
from .models import TrainingCheckpoint, TrainingDataset, TrainingJob, TrainingModelVersion
from .trainers import BUILTIN_TRAINERS

PROMOTE_ACTION = "training.promote"
BUNDLED_DEMO = Path(__file__).parent / "bundled" / "demo_intents.jsonl"
TERMINAL = {JobState.succeeded.value, JobState.failed.value, JobState.cancelled.value}
BAD_LICENSES = {"unknown", "none", "n/a", "na", "unlicensed"}
REGRESSION_TOLERANCE = 0.02
MAX_ERRORS = 20
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")


def bundled_demo_items() -> list[dict[str, Any]]:
    """Small hand-written intent dataset shipped for the demonstration trainer (40 items, 4 labels)."""
    return [json.loads(line) for line in BUNDLED_DEMO.read_text(encoding="utf-8").splitlines() if line.strip()]


def _norm(text: str) -> str:
    return _WS.sub(" ", _PUNCT.sub(" ", text.casefold())).strip()


# ------------------------------------------------------------------ trainers
def all_trainers() -> dict[str, TrainerPlugin]:
    return {**BUILTIN_TRAINERS, **list_plugins(PLUGIN_TRAINER)}


def get_trainer(name: str) -> TrainerPlugin:
    t = all_trainers().get(name)
    if t is None:
        raise ValidationFailed(f"Unknown trainer '{name}'", details={"known": sorted(all_trainers())})
    return t


def list_trainers() -> list[TrainerOut]:
    out = []
    for name, t in sorted(all_trainers().items()):
        detail = t.detail() if hasattr(t, "detail") else ""
        out.append(TrainerOut(name=name, description=getattr(t, "description", ""), availability=t.availability(),
                              requires_gpu=t.requires_gpu, config_schema=t.config_schema, detail=detail))
    return out


# ------------------------------------------------------------------ datasets
def dataset_out(d: TrainingDataset) -> DatasetOut:
    return DatasetOut(
        id=d.id, name=d.name, task=d.task, status=d.status, item_count=len(d.items), label_counts=d.label_counts,
        duplicates_removed=d.duplicates_removed, source=d.source, license=d.license, sha256=d.sha256, errors=d.errors,
        splits=({k: len(v) for k, v in d.splits.items()} if d.splits else None),
        leakage=LeakageReport.model_validate(d.leakage) if d.leakage else None,
        created_by=d.created_by, created_at=d.created_at)


def _validate_items(raw: list[dict[str, Any]]) -> tuple[list[dict[str, str]], int, list[str]]:
    errors: list[str] = []

    def err(msg: str) -> None:
        if len(errors) < MAX_ERRORS:
            errors.append(msg)

    seen_ids: set[str] = set()
    by_norm: dict[str, dict[str, str]] = {}
    kept: list[dict[str, str]] = []
    dups = 0
    for i, it in enumerate(raw):
        text, label, iid = it.get("text"), it.get("label"), it.get("id", f"item-{i}")
        if not isinstance(iid, str) or not iid or len(iid) > 120:
            err(f"item {i}: id must be a non-empty string up to 120 chars")
            continue
        if iid in seen_ids:
            err(f"item {i}: duplicate id '{iid}'")
            continue
        seen_ids.add(iid)
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
            err(f"item {iid}: text must be a non-empty string up to 20000 chars")
            continue
        if not isinstance(label, str) or not label.strip() or len(label) > 120:
            err(f"item {iid}: label must be a non-empty string up to 120 chars")
            continue
        n = _norm(text)
        if not n:
            err(f"item {iid}: text has no word characters")
            continue
        prev = by_norm.get(n)
        if prev is not None:
            dups += 1
            if prev["label"] != label:
                err(f"items {prev['id']} and {iid}: same text with conflicting labels")
            continue
        row = {"id": iid, "text": text, "label": label}
        by_norm[n] = row
        kept.append(row)
    return kept, dups, errors


def create_dataset(db: Session, ctx: AuthContext, body: DatasetCreate) -> TrainingDataset:
    kept, dups, errors = _validate_items(body.items)
    if body.task != "text_classification":
        errors.append(f"unsupported task '{body.task}' (only text_classification)")
    allow = {x.lower() for x in lv._policy(db, ctx)["licence_allowlist"]}  # same tenant allowlist as learning_validation
    lic = _WS.sub("", body.license.strip().casefold())
    if lic in BAD_LICENSES or lic not in {_WS.sub("", a) for a in allow}:
        errors.append("licence is not on the tenant licence allowlist (see learning validation policy); "
                      "unknown or unlisted licences are not accepted for training data")
    blocked = [r["id"] for r in kept if security.scan_text(None, None, r["text"]).verdict == ScanVerdict.blocked]
    if blocked:
        errors.append(f"{len(blocked)} item(s) matched injection/secret rules and were blocked: {blocked[:5]}")
    counts = dict(sorted(Counter(r["label"] for r in kept).items()))
    if not errors and len(counts) < 2:
        errors.append("dataset needs at least two distinct labels")
    if not errors and len(kept) < 3:
        errors.append("dataset needs at least three items after deduplication")
    canon = json.dumps(sorted(kept, key=lambda r: r["id"]), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    d = TrainingDataset(
        tenant_id=ctx.tenant_id, name=body.name, task=body.task, status="invalid" if errors else "valid",
        description=body.description, items=kept, label_counts=counts, duplicates_removed=dups, source=body.source,
        license=body.license, sha256=hashlib.sha256(canon.encode()).hexdigest(), errors=errors, created_by=ctx.user_id)
    db.add(d)
    db.flush()
    audit.record(db, ctx, "training.dataset.create", resource_type="training_dataset", resource_id=d.id,
                 details={"name": d.name, "status": d.status, "items": len(kept), "duplicates_removed": dups,
                          "source": d.source, "license": d.license})
    db.commit()
    return d


def get_dataset(db: Session, ctx: AuthContext, dataset_id: uuid.UUID) -> TrainingDataset:
    d = db.execute(select(TrainingDataset).where(TrainingDataset.id == dataset_id,
                                                 TrainingDataset.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if d is None:
        raise NotFound("Dataset not found")
    return d


def list_datasets(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None
                  ) -> tuple[list[TrainingDataset], str | None]:
    return paginate(db, select(TrainingDataset).where(TrainingDataset.tenant_id == ctx.tenant_id),
                    TrainingDataset, limit=limit, cursor=cursor)


def split_items(d: TrainingDataset) -> dict[str, list[dict[str, str]]]:
    by_id = {it["id"]: it for it in d.items}
    return {k: [by_id[i] for i in ids if i in by_id] for k, ids in (d.splits or {}).items()}


def split_dataset(db: Session, ctx: AuthContext, dataset_id: uuid.UUID, body: SplitDatasetIn) -> TrainingDataset:
    d = get_dataset(db, ctx, dataset_id)
    if d.status != "valid":
        raise ValidationFailed("Only valid datasets can be split", details={"errors": d.errors})
    if len(d.items) < 3:
        raise ValidationFailed("Dataset too small to split")
    if db.execute(select(func.count()).select_from(TrainingJob).where(
            TrainingJob.dataset_id == d.id, TrainingJob.tenant_id == ctx.tenant_id)).scalar_one():
        # models are trained on this split and regression tests score on its test partition: re-splitting would leak
        raise Conflict("Dataset is referenced by training jobs; its split is frozen. Create a new dataset to re-split")
    res = lv.make_split(db, ctx, SplitIn(items=[DatasetItem(id=i["id"], text=i["text"], label=i["label"])
                                               for i in d.items], ratios=body.ratios, seed=body.seed))
    parts = {"train": res.train, "validation": res.validation, "test": res.test}
    empty = [k for k, v in parts.items() if not v]
    if empty:
        raise ValidationFailed("Split produced empty partitions; use different ratios or more data",
                               details={"empty": empty})
    by_id = {i["id"]: i["label"] for i in d.items}
    if len({by_id[i] for i in res.train}) < 2:
        raise ValidationFailed("Training partition would contain fewer than two labels")
    d.splits, d.split_seed, d.leakage = parts, body.seed, res.leakage.model_dump(mode="json")
    audit.record(db, ctx, "training.dataset.split", resource_type="training_dataset", resource_id=d.id,
                 details={"seed": body.seed, "sizes": {k: len(v) for k, v in parts.items()},
                          "leakage_ok": res.leakage.ok})
    db.commit()
    return d


def leakage_check_splits(db: Session, ctx: AuthContext, d: TrainingDataset) -> LeakageReport:
    """Re-run the leakage check on the stored split assignment (used before every job)."""
    assign = {i: k for k, ids in (d.splits or {}).items() for i in ids}
    items = [DatasetItem(id=i["id"], text=i["text"], label=i["label"], split=assign.get(i["id"])) for i in d.items]
    return lv.leakage_check(db, ctx, LeakageIn(items=items))


# ------------------------------------------------------------------ jobs
def job_out(j: TrainingJob) -> JobOut:
    return JobOut(id=j.id, name=j.name, dataset_id=j.dataset_id, trainer=j.trainer, config=j.config,
                  state=JobState(j.state), task_id=j.task_id, metrics=j.metrics, model_id=j.model_id, error=j.error,
                  simulated=j.simulated, created_by=j.created_by, created_at=j.created_at, finished_at=j.finished_at)


def get_job(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> TrainingJob:
    j = db.execute(select(TrainingJob).where(TrainingJob.id == job_id,
                                             TrainingJob.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if j is None:
        raise NotFound("Training job not found")
    return j


def list_jobs(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, state: JobState | None
              ) -> tuple[list[TrainingJob], str | None]:
    stmt = select(TrainingJob).where(TrainingJob.tenant_id == ctx.tenant_id)
    if state is not None:
        stmt = stmt.where(TrainingJob.state == state.value)
    return paginate(db, stmt, TrainingJob, limit=limit, cursor=cursor)


def create_job(db: Session, ctx: AuthContext, body: JobCreate, engine: Any) -> TrainingJob:
    trainer = get_trainer(body.trainer)
    if trainer.availability() not in (Availability.available, Availability.simulation):
        raise Unavailable(f"Trainer '{body.trainer}' is {trainer.availability().value}",
                          details={"detail": trainer.detail() if hasattr(trainer, "detail") else ""})
    d = get_dataset(db, ctx, body.dataset_id)
    if d.status != "valid":
        raise ValidationFailed("Dataset is not valid", details={"errors": d.errors})
    if not d.splits:
        raise ValidationFailed("Split the dataset (leakage-checked) before training")
    report = leakage_check_splits(db, ctx, d)
    if not report.ok:
        raise ValidationFailed("Dataset splits leak between partitions; re-split",
                               details={"findings": len(report.findings)})
    config = trainer.validate_config(body.config) if hasattr(trainer, "validate_config") else dict(body.config)
    security.require_allowed(db, ctx, "training.job.create", resource=f"dataset:{d.id}")
    j = TrainingJob(tenant_id=ctx.tenant_id, name=body.name, dataset_id=d.id, trainer=body.trainer, config=config,
                    state=JobState.queued.value, created_by=ctx.user_id,
                    simulated=trainer.availability() == Availability.simulation)
    db.add(j)
    db.flush()
    audit.record(db, ctx, "training.job.create", resource_type="training_job", resource_id=j.id,
                 details={"name": j.name, "dataset_id": str(d.id), "trainer": j.trainer, "dataset_sha256": d.sha256})
    task = tasks_service.submit(db, ctx, TaskCreate(kind="training.run", title=f"training: {j.name}"[:200],
                                                    input={"job_id": str(j.id)}), engine)
    db.refresh(j)
    if j.task_id is None:
        j.task_id = task.id
    db.commit()
    return j


def cancel_job(db: Session, ctx: AuthContext, job_id: uuid.UUID, engine: Any) -> TrainingJob:
    j = get_job(db, ctx, job_id)
    if j.state in TERMINAL:
        raise Conflict(f"Job is already {j.state}")
    j.state, j.finished_at = JobState.cancelled.value, utcnow()
    audit.record(db, ctx, "training.job.cancel", resource_type="training_job", resource_id=j.id)
    db.commit()
    if j.task_id is not None:
        try:
            tasks_service.cancel(db, ctx, j.task_id, engine)
        except AppError:
            db.rollback()  # task already finished/cancelled: the job row is authoritative
    db.refresh(j)
    return j


def checkpoint_out(c: TrainingCheckpoint) -> CheckpointOut:
    return CheckpointOut(id=c.id, job_id=c.job_id, epoch=c.epoch, metrics=c.metrics, object_id=c.object_id,
                         sha256=c.sha256, created_at=c.created_at)


def list_checkpoints(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> list[TrainingCheckpoint]:
    get_job(db, ctx, job_id)
    return list(db.execute(select(TrainingCheckpoint).where(
        TrainingCheckpoint.job_id == job_id, TrainingCheckpoint.tenant_id == ctx.tenant_id)
        .order_by(TrainingCheckpoint.epoch)).scalars())


def store_bytes(db: Session, tenant_id: uuid.UUID, name: str, data: bytes, created_by: uuid.UUID | None
                ) -> tuple[uuid.UUID | None, str]:
    """(object_id | None, sha256). object_id is None when no object store is registered (bytes then NOT retained
    for checkpoints; model versions keep an inline blob instead)."""
    store = get_service("object_store")
    if store is None:
        return None, hashlib.sha256(data).hexdigest()
    obj = store.put(db, tenant_id, Namespace.checkpoints, name, data, content_type="application/x-npz",
                    created_by=created_by)
    return obj.id, obj.sha256


# ------------------------------------------------------------------ model registry
def model_out(m: TrainingModelVersion) -> ModelVersionOut:
    return ModelVersionOut(id=m.id, name=m.name, version=m.version, trainer=m.trainer, job_id=m.job_id,
                           stage=ModelStage(m.stage), metrics=m.metrics, regression=m.regression,
                           object_id=m.object_id, sha256=m.sha256, created_at=m.created_at)


def get_model(db: Session, ctx: AuthContext, model_id: uuid.UUID) -> TrainingModelVersion:
    m = db.execute(select(TrainingModelVersion).where(
        TrainingModelVersion.id == model_id, TrainingModelVersion.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if m is None:
        raise NotFound("Model version not found")
    return m


def list_models(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, name: str | None,
                stage: ModelStage | None) -> tuple[list[TrainingModelVersion], str | None]:
    stmt = select(TrainingModelVersion).where(TrainingModelVersion.tenant_id == ctx.tenant_id)
    if name:
        stmt = stmt.where(TrainingModelVersion.name == name)
    if stage is not None:
        stmt = stmt.where(TrainingModelVersion.stage == stage.value)
    return paginate(db, stmt, TrainingModelVersion, limit=limit, cursor=cursor)


def register_model(db: Session, tenant_id: uuid.UUID, job: TrainingJob, model_bytes: bytes,
                   metrics: dict[str, Any]) -> TrainingModelVersion:
    last = db.execute(select(func.max(TrainingModelVersion.version)).where(
        TrainingModelVersion.tenant_id == tenant_id, TrainingModelVersion.name == job.name)).scalar_one()
    object_id: uuid.UUID | None = None
    blob: bytes | None = model_bytes
    sha = hashlib.sha256(model_bytes).hexdigest()
    if get_service("object_store") is not None:
        object_id, sha = store_bytes(db, tenant_id, f"{job.name}-v{(last or 0) + 1}.npz", model_bytes, job.created_by)
        blob = None
    m = TrainingModelVersion(tenant_id=tenant_id, name=job.name, version=(last or 0) + 1, trainer=job.trainer,
                             job_id=job.id, dataset_id=job.dataset_id, stage=ModelStage.candidate.value,
                             metrics=metrics, object_id=object_id, blob=blob, sha256=sha)
    db.add(m)
    db.flush()
    return m


def load_model_bytes(db: Session, m: TrainingModelVersion) -> bytes:
    if m.blob is not None:
        data = bytes(m.blob)
    elif m.object_id is not None:
        store = get_service("object_store")
        if store is None:
            raise Unavailable("Object store is not available; model bytes cannot be read")
        data = store.get(db, m.tenant_id, m.object_id)
    else:
        raise NotFound("Model bytes are not stored")
    if hashlib.sha256(data).hexdigest() != m.sha256:
        raise Conflict("Stored model failed its checksum")
    return data


def _flat(metrics: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for part in ("train", "validation", "test"):
        for k, v in (metrics.get(part) or {}).items():
            if isinstance(v, int | float) and not isinstance(v, bool) and not math.isnan(v):
                out[f"{part}.{k}"] = float(v)
    return out


def compare_models(db: Session, ctx: AuthContext, model_id: uuid.UUID, body: CompareModelsIn) -> CompareModelsOut:
    a, b = get_model(db, ctx, model_id), get_model(db, ctx, body.other_id)
    fa, fb = _flat(a.metrics), _flat(b.metrics)
    deltas: dict[str, float | None] = {k: round(fa[k] - fb[k], 6) if k in fa and k in fb else None
                                       for k in sorted(set(fa) | set(fb))}
    notes = ["delta = metric(a) - metric(b); higher is better for accuracy/macro_f1, lower for loss"]
    comparable = a.dataset_id == b.dataset_id and a.trainer == b.trainer
    if a.dataset_id != b.dataset_id:
        notes.append("models were trained/evaluated on different datasets: test metrics are not directly comparable")
    if a.trainer != b.trainer:
        notes.append("different trainers")
    return CompareModelsOut(a=a.id, b=b.id, metrics_a=a.metrics, metrics_b=b.metrics, deltas=deltas,
                            comparable=comparable, notes=notes)


def regression_test(db: Session, ctx: AuthContext, model_id: uuid.UUID) -> RegressionOut:
    """Evaluate this version and the previous version of the same name on this version's TEST split. Items the previous
    model could have trained on (other dataset) are excluded so it is not advantaged by leakage."""
    m = get_model(db, ctx, model_id)
    prev = db.execute(select(TrainingModelVersion).where(
        TrainingModelVersion.tenant_id == ctx.tenant_id, TrainingModelVersion.name == m.name,
        TrainingModelVersion.version < m.version).order_by(TrainingModelVersion.version.desc())).scalars().first()
    detail: dict[str, Any] = {"metric": "test.accuracy", "tolerance": REGRESSION_TOLERANCE}
    passed: bool | None = None
    if prev is None:
        detail["reason"] = "no earlier version to compare against"
    else:
        ds = get_dataset(db, ctx, m.dataset_id)
        test = split_items(ds).get("test", [])
        excluded = 0
        if prev.dataset_id != m.dataset_id:
            pds = get_dataset(db, ctx, prev.dataset_id)
            seen = {_norm(it["text"]) for it in pds.items}
            kept = [it for it in test if _norm(it["text"]) not in seen]
            excluded, test = len(test) - len(kept), kept
        detail.update(previous_version=prev.version, previous_model_id=str(prev.id), n_items=len(test), excluded=excluded)
        if prev.trainer != m.trainer:
            detail["reason"] = "different trainers: not comparable"
        elif len(test) < 2:
            detail["reason"] = "fewer than 2 comparable test items"
        else:
            tr = get_trainer(m.trainer)
            new = tr.evaluate(load_model_bytes(db, m), test)
            old = tr.evaluate(load_model_bytes(db, prev), test)
            detail.update(new=new, previous=old)
            passed = new["accuracy"] >= old["accuracy"] - REGRESSION_TOLERANCE
    m.regression = {"passed": passed, "detail": detail, "ran_at": utcnow().isoformat()}
    audit.record(db, ctx, "training.model.regression_test", resource_type="training_model", resource_id=m.id,
                 details={"passed": passed, "previous_version": detail.get("previous_version")})
    db.commit()
    return RegressionOut(model_id=m.id, passed=passed, detail=detail)


_ALLOWED = {ModelStage.candidate: {ModelStage.validated, ModelStage.retired},
            ModelStage.validated: {ModelStage.active, ModelStage.retired},
            ModelStage.active: {ModelStage.retired}, ModelStage.retired: set()}


def _gate_active(db: Session, ctx: AuthContext, m: TrainingModelVersion, approval_id: uuid.UUID | None,
                 rollback: bool) -> None:
    """Promotion to `active` needs a human approval bound to this exact model and action (single use)."""
    context = {"model_id": str(m.id), "stage": "active", "rollback": rollback}
    resource = f"model:{m.id}"
    security.assert_not_stopped(db, ctx)
    if approval_id is not None:
        security.consume_approval(db, ctx, approval_id, PROMOTE_ACTION, resource=resource, context=context)
    else:
        security.require_allowed(db, ctx, PROMOTE_ACTION, resource=resource, context=context)


def _activate(db: Session, ctx: AuthContext, m: TrainingModelVersion, approval_id: uuid.UUID | None,
              rollback: bool) -> int | None:
    _gate_active(db, ctx, m, approval_id, rollback)
    cur = db.execute(select(TrainingModelVersion).where(
        TrainingModelVersion.tenant_id == ctx.tenant_id, TrainingModelVersion.name == m.name,
        TrainingModelVersion.stage == ModelStage.active.value, TrainingModelVersion.id != m.id)).scalars().all()
    for c in cur:
        c.stage = ModelStage.retired.value
    m.stage = ModelStage.active.value
    return cur[0].version if cur else None


def change_stage(db: Session, ctx: AuthContext, model_id: uuid.UUID, body: StageChangeIn) -> TrainingModelVersion:
    m = get_model(db, ctx, model_id)
    cur, new = ModelStage(m.stage), body.stage
    if new not in _ALLOWED[cur]:
        raise Conflict(f"Cannot move from {cur.value} to {new.value}")
    if new == ModelStage.validated:
        if m.regression is None:
            raise Conflict("Run the regression test before validating")
        if m.regression.get("passed") is False:
            raise Conflict("Regression test failed; model cannot be validated")
    prev_active: int | None = None
    if new == ModelStage.active:
        prev_active = _activate(db, ctx, m, body.approval_id, rollback=False)
    else:
        m.stage = new.value
    audit.record(db, ctx, "training.model.stage", resource_type="training_model", resource_id=m.id,
                 details={"from": cur.value, "to": new.value, "name": m.name, "version": m.version,
                          "approval_id": str(body.approval_id) if body.approval_id else None,
                          "previous_active_version": prev_active})
    db.commit()
    return m


def rollback(db: Session, ctx: AuthContext, model_id: uuid.UUID, body: StageChangeIn) -> RollbackOut:
    if body.stage != ModelStage.active:
        raise ValidationFailed("rollback requires stage 'active'")
    m = get_model(db, ctx, model_id)
    if m.stage == ModelStage.active.value:
        raise Conflict("Version is already active")
    if m.stage == ModelStage.candidate.value:
        raise Conflict("Candidate versions have not been validated; they cannot be rolled back to")
    prev = _activate(db, ctx, m, body.approval_id, rollback=True)
    audit.record(db, ctx, "training.model.rollback", resource_type="training_model", resource_id=m.id,
                 details={"name": m.name, "restored_version": m.version, "previous_active_version": prev,
                          "approval_id": str(body.approval_id) if body.approval_id else None})
    db.commit()
    return RollbackOut(name=m.name, restored_version=m.version, previous_active_version=prev)


# ------------------------------------------------------------------ overview
def overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    def n(model: Any) -> int:
        return db.execute(select(func.count()).select_from(model).where(model.tenant_id == ctx.tenant_id)).scalar_one()

    active = db.execute(select(TrainingModelVersion).where(
        TrainingModelVersion.tenant_id == ctx.tenant_id, TrainingModelVersion.stage == ModelStage.active.value)
        .order_by(TrainingModelVersion.created_at.desc())).scalars().first()
    return {"datasets": n(TrainingDataset), "jobs": n(TrainingJob), "models": n(TrainingModelVersion),
            "active_model": f"{active.name} v{active.version}" if active else None}
