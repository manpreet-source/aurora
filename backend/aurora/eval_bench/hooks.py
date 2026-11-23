"""Startup wiring: dataset location + overview contributor."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from . import suites
from .models import EvalBenchRun
from .scoring import overall, suite_scores


def overview(db: Session, ctx: AuthContext) -> dict:
    base = select(EvalBenchRun).where(EvalBenchRun.tenant_id == ctx.tenant_id)
    runs = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    last = db.execute(base.where(EvalBenchRun.state == "completed")
                      .order_by(EvalBenchRun.created_at.desc(), EvalBenchRun.id.desc()).limit(1)).scalar_one_or_none()
    return {"runs": runs, "last_run_at": last.created_at if last else None,
            "last_overall": overall(suite_scores(db, last)) if last else None,
            "last_run_simulated": last.simulated if last else None}


def install(app: FastAPI) -> None:
    settings = getattr(app.state, "settings", None)
    suites.configure(settings.datasets_path if settings is not None else None)
    suites.reload()
    registry.register_overview_contributor("evaluation", overview)
