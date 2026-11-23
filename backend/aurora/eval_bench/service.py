"""Read-only service surface over real eval runs, consumed by evo_pipeline's eval adapter (evo_pipeline/evalport.py).

It reads persisted runs and compares them with the same logic as the HTTP routes. It deliberately exposes no
`create_run`/`start_run`: eval_bench cannot evaluate a candidate override, so callers get an honest `unavailable`."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..contracts.eval_bench import CompareRunsIn, CompareRunsOut, EvalRunOut, RunState
from ..pagination import paginate
from . import router
from .models import EvalBenchRun


def get_run_out(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> EvalRunOut:
    """Raises NotFound (404) for an unknown run or one of another tenant."""
    return router._out(db, router._get_run(db, run_id, ctx))


def compare_runs(db: Session, ctx: AuthContext, body: CompareRunsIn) -> CompareRunsOut:
    return router.compare_runs(body, ctx, db)


def list_runs(db: Session, ctx: AuthContext, *, limit: int = 50, cursor: str | None = None,
              state: RunState | None = None) -> tuple[list[EvalRunOut], str | None]:
    stmt = select(EvalBenchRun).where(EvalBenchRun.tenant_id == ctx.tenant_id)
    if state is not None:
        stmt = stmt.where(EvalBenchRun.state == state.value)
    rows, nxt = paginate(db, stmt, EvalBenchRun, limit=limit, cursor=cursor)
    return [router._out(db, r) for r in rows], nxt
