"""The scheduler loop. `tick()` is the whole algorithm (callable directly, e.g. from tests); the thread only calls it."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..clock import utcnow
from ..db import session_scope
from . import service
from .models import LearningJob, LearningJobRun

log = logging.getLogger("aurora.learning_sched")


@dataclass
class TickResult:
    triggered: int = 0
    dispatched: int = 0
    reconciled: int = 0
    errors: int = 0


@dataclass
class Scheduler:
    factory: sessionmaker[Session]
    tick_seconds: float = 30.0
    engine_getter: Any = None  # callable -> WorkflowEngine | None
    last_tick_at: datetime | None = None
    _thread: threading.Thread | None = field(default=None, repr=False)
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def engine(self) -> Any:
        return self.engine_getter() if self.engine_getter else None

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="learning-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - the loop must survive any single failure
                log.exception("scheduler tick failed")
            self._stop.wait(self.tick_seconds)

    def tick(self, now: datetime | None = None) -> TickResult:
        return tick(self.factory, self.engine(), now, self)


def _lock(factory: sessionmaker[Session]) -> Any:
    from ..tasks.runtime import db_lock
    return db_lock(factory)


def tick(factory: sessionmaker[Session], engine: Any, now: datetime | None = None,
         sched: Scheduler | None = None) -> TickResult:
    """One pass, per tenant: reconcile in-flight runs, fire due jobs, dispatch due (incl. retry) runs.
    State is read from the DB each pass, so a restarted process simply continues."""
    now = now or utcnow()
    res = TickResult()
    with _lock(factory), session_scope(factory) as probe:  # un-tenanted: discover which tenants have scheduler state
        tenants = set(probe.execute(select(LearningJob.tenant_id).where(LearningJob.deleted_at.is_(None))).scalars())
        tenants |= set(probe.execute(select(LearningJobRun.tenant_id).where(
            LearningJobRun.status.in_(service.IN_FLIGHT))).scalars())
    for tid in sorted(tenants, key=str):
        try:
            with _lock(factory), session_scope(factory, tenant_id=tid) as db:
                res.reconciled += service.reconcile_tenant(db, tid)
                db.commit()
                jobs, _ = service.due_work(db, now)
                for j in jobs:
                    if service.trigger_due_job(db, j, now) is not None:
                        res.triggered += 1
                db.commit()
                _, runs = service.due_work(db, now)
                for r in runs:
                    jb = db.get(LearningJob, r.job_id)
                    if jb is None or jb.deleted_at is not None:
                        continue
                    if jb.status != "active" and r.trigger != "manual":  # paused/disabled jobs run nothing unattended
                        r.status, r.finished_at, r.error = "cancelled", now, f"job is {jb.status}"
                        db.commit()
                        continue
                    service.dispatch(db, jb, r, engine)
                    db.commit()
                    res.dispatched += 1
        except Exception:  # noqa: BLE001
            res.errors += 1
            log.exception("scheduler tick failed for tenant %s", tid)
    if sched is not None:
        sched.last_tick_at = now
    return res
