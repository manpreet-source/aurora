"""DbWorkflowEngine: DB-backed async task runner implementing contracts.tasks.WorkflowEngine.

* The database IS the queue: submit() only wakes the dispatcher; `queued` rows are claimed with a compare-and-set
  UPDATE (status='queued' -> 'running'), so a row is executed by at most one worker and survives restarts.
* Handlers run in a thread pool; cancellation is cooperative (CancellationToken). A monitor thread heartbeats
  running tasks, propagates DB `cancel_requested`, deadlines and STOP into the tokens.
* recover() (run on start) marks `running` rows nobody owns as `interrupted`; the user resumes from the checkpoint.
* Single-instance assumption: all `running` rows at start() are orphans. A multi-instance deployment would use a
  durable engine (Temporal) behind the same interface instead; never two engines on one lifecycle.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from ..clock import utcnow
from ..contracts.budgets import BudgetEnvelope
from ..contracts.common import AuthContext
from ..contracts.intelligence import CancellationToken, Cancelled, ExecutionContext
from ..contracts.tasks import TaskContext, TaskStatus
from ..errors import AppError, ApprovalRequired, Conflict, SystemStopped
from . import compute_wiring, gates, kinds, service
from .models import TasksTask
from .runtime import TaskEmitter, tenant_session

log = logging.getLogger("aurora.tasks.engine")

STOP_REASONS = {"user": TaskStatus.cancelled, "system_stop": TaskStatus.paused,
                "shutdown": TaskStatus.interrupted, "deadline": TaskStatus.failed}


class DbWorkflowEngine:
    def __init__(self, session_factory: sessionmaker[Session], *, max_workers: int = 4,
                 poll_interval: float = 0.5, monitor_interval: float = 1.0,
                 compute_wait_seconds: float = compute_wiring.DEFAULT_WAIT_SECONDS) -> None:
        self.compute_wait = compute_wait_seconds
        self._factory = session_factory
        self.max_workers = max(1, max_workers)
        self._poll, self._monitor_every = poll_interval, monitor_interval
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._halt = threading.Event()
        self._pool: ThreadPoolExecutor | None = None
        self._threads: list[threading.Thread] = []
        self._active: dict[uuid.UUID, dict[str, Any]] = {}  # id -> {token, auth, deadline}
        self._stop_noted: set[uuid.UUID] = set()
        self.started = False

    # ---------------------------------------------------------------- WorkflowEngine protocol
    def start(self) -> None:
        if self.started:
            return
        self._halt.clear()
        self._pool = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="aurora-task")
        n = self.recover()
        if n:
            log.warning("tasks: %d orphaned running task(s) marked interrupted", n)
        for name, fn in (("dispatcher", self._dispatch_loop), ("monitor", self._monitor_loop)):
            th = threading.Thread(target=fn, name=f"aurora-tasks-{name}", daemon=True)
            th.start()
            self._threads.append(th)
        self.started = True
        self._wake.set()

    def stop(self, timeout: float = 10.0) -> None:
        if not self.started:
            return
        self._halt.set()
        self._wake.set()
        with self._lock:
            for a in self._active.values():
                a["token"].cancel("shutdown")
        for th in self._threads:
            th.join(timeout=timeout)
        self._threads.clear()
        deadline = utcnow() + timedelta(seconds=timeout)
        while self._active and utcnow() < deadline:
            self._halt.wait(0.05)
        if self._active:
            log.error("tasks: %d task(s) still running at shutdown; they will be recovered as interrupted",
                      len(self._active))
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self.started = False

    def submit(self, task_id: uuid.UUID) -> None:
        self._wake.set()

    def cancel(self, task_id: uuid.UUID) -> None:
        with self._lock:
            a = self._active.get(task_id)
        if a is not None:
            a["token"].cancel("user")
        self._wake.set()

    def has_capacity(self) -> bool:
        with self._lock:
            return len(self._active) < self.max_workers

    def resume(self, task_id: uuid.UUID, lease: Any = None) -> None:
        """queued rows are picked up by the dispatcher; an approval-resumed row is already `running` -> adopt it."""
        with tenant_session(self._factory, None) as db:
            t = db.get(TasksTask, task_id)
            adopt = t is not None and t.status == "running"
        with self._lock:
            owned = task_id in self._active
        if adopt and not owned:
            self._launch(task_id, lease)
        elif lease is not None:  # not adopted: never leak the lease taken for it
            self._release_lease_for(task_id, lease)
        self._wake.set()

    def _release_lease_for(self, task_id: uuid.UUID, lease: Any) -> None:
        with tenant_session(self._factory, None) as db:
            t = db.get(TasksTask, task_id)
            if t is not None:
                gates.release_lease(db, service.auth_for(t), lease)

    def recover(self) -> int:
        count = 0
        with tenant_session(self._factory, None) as db:  # explicit cross-tenant system work
            with self._lock:
                owned = set(self._active)
            rows = db.execute(select(TasksTask).where(TasksTask.status == "running")).scalars().all()
            for t in rows:
                if t.id in owned:
                    continue
                service.transition(db, t, TaskStatus.interrupted,
                                   error="Worker stopped while the task was running; resume to continue "
                                         "from the last checkpoint",
                                   message="interrupted (recovered on startup)")
                service.audit_failure(db, t, "interrupted: worker process stopped")
                count += 1
        return count

    # ---------------------------------------------------------------- loops
    def _dispatch_loop(self) -> None:
        shared = self._shares_one_connection()
        while not self._halt.is_set():
            woken = self._wake.wait(self._poll)
            self._wake.clear()
            if shared and not woken:
                continue  # idle poll skipped: it would interleave with a request on the one shared connection
            try:
                while not self._halt.is_set() and len(self._active) < self.max_workers:
                    claimed = self._claim_next()
                    if claimed is None:
                        break
                    self._launch(*claimed)
            except Exception:  # noqa: BLE001
                log.exception("tasks dispatcher iteration failed")  # logged; loop must survive transient DB errors

    def _shares_one_connection(self) -> bool:
        """In-memory SQLite (StaticPool) shares ONE connection across threads, so a background poll can interleave with
        a request's transaction ("no such savepoint"). Submissions wake the dispatcher explicitly, so only the idle
        poll is skipped there. File-backed SQLite and Postgres keep the normal cadence."""
        bind = self._factory.kw.get("bind")
        return bind is not None and isinstance(bind.pool, StaticPool)

    def _claim_next(self) -> tuple[uuid.UUID, Any] | None:
        """Claim the next runnable queued task. Tenants that are STOPped or at their compute limit are excluded
        from further scans, so they can never starve other tenants (no head-of-line blocking)."""
        blocked: set[uuid.UUID] = set()
        seen: set[uuid.UUID] = set()
        with tenant_session(self._factory, None) as db:
            while True:
                stmt = select(TasksTask).where(TasksTask.status == "queued")
                if blocked:
                    stmt = stmt.where(TasksTask.tenant_id.notin_(blocked))
                if seen:
                    stmt = stmt.where(TasksTask.id.notin_(seen))
                rows = db.execute(stmt.order_by(TasksTask.priority.desc(), TasksTask.created_at, TasksTask.id)
                                  .limit(25)).scalars().all()
                if not rows:
                    return None
                for t in rows:
                    seen.add(t.id)
                    if t.tenant_id in blocked:
                        continue
                    auth = service.live_auth(db, t)
                    if auth is None:  # user deactivated / tenant inactive: never start
                        service.transition(db, t, TaskStatus.cancelled,
                                           message="cancelled: task owner is no longer active")
                        continue
                    if gates.is_stopped(db, auth):  # STOP holds tasks in the queue, nothing starts
                        blocked.add(t.tenant_id)
                        if t.id not in self._stop_noted:
                            self._stop_noted.add(t.id)
                            service.append_event_by_id(db, t.tenant_id, t.id, "log",
                                                       {"level": "warning",
                                                        "message": "start held: system STOP engaged"})
                        continue
                    self._stop_noted.discard(t.id)
                    free, lease = gates.acquire_lease(db, auth, str(t.id))
                    if not free:
                        blocked.add(t.tenant_id)  # compute limit reached for this tenant: stays queued
                        continue
                    try:
                        service.transition(db, t, TaskStatus.running, attempt=t.attempt + 1)
                    except Conflict:
                        gates.release_lease(db, auth, lease)
                        continue  # another claimer won
                    return t.id, lease

    def _launch(self, task_id: uuid.UUID, lease: Any = None) -> None:
        with self._lock:
            if task_id in self._active or self._pool is None:
                return
            self._active[task_id] = {"token": CancellationToken(), "auth": None, "deadline": None,
                                     "lease": lease}
        try:
            self._pool.submit(self._execute, task_id)
        except RuntimeError:  # pool shut down mid-claim: leave for recovery
            with self._lock:
                self._active.pop(task_id, None)

    def _monitor_loop(self) -> None:
        while not self._halt.wait(self._monitor_every):
            try:
                self._monitor_once()
            except Exception:  # noqa: BLE001
                log.exception("tasks monitor iteration failed")

    def _monitor_once(self) -> None:
        with self._lock:
            snap = {k: dict(v) for k, v in self._active.items()}
        if not snap:
            return
        now = utcnow()
        with tenant_session(self._factory, None) as db:
            db.execute(update(TasksTask).where(TasksTask.id.in_(list(snap))).values(heartbeat_at=now)
                       .execution_options(synchronize_session=False))
            flagged = set(db.execute(select(TasksTask.id).where(TasksTask.id.in_(list(snap)),
                                                                TasksTask.cancel_requested.is_(True))).scalars())
            for tid, a in snap.items():
                tok: CancellationToken = a["token"]
                if tok.is_cancelled:
                    continue
                if tid in flagged:
                    tok.cancel("user")
                elif a["deadline"] is not None and now >= a["deadline"]:
                    tok.cancel("deadline")
                elif a["auth"] is not None and not self._principal_active(db, tid):
                    tok.cancel("user")
                elif a["auth"] is not None and gates.is_stopped(db, a["auth"]):
                    tok.cancel("system_stop")

    @staticmethod
    def _principal_active(db: Any, task_id: uuid.UUID) -> bool:
        t = db.get(TasksTask, task_id)
        return t is not None and service.live_auth(db, t) is not None

    # ---------------------------------------------------------------- execution
    def _finish(self, task_id: uuid.UUID, to: TaskStatus, *, error: str | None = None,
                result: dict[str, Any] | None = None, message: str | None = None, **fields: Any) -> None:
        try:
            with tenant_session(self._factory, None) as db:
                t = db.get(TasksTask, task_id)
                if t is None:
                    return
                service.transition(db, t, to, error=error, result=result, message=message, **fields)
                if to == TaskStatus.failed:
                    service.audit_failure(db, t, error or "failed")
        except Conflict:
            log.warning("task %s: terminal transition to %s lost a race", task_id, to)

    def _await_approval(self, task_id: uuid.UUID, exc: ApprovalRequired) -> None:
        aid = (exc.details or {}).get("approval_id")
        self._finish(task_id, TaskStatus.waiting_approval, message=f"waiting for approval {aid or ''}".strip(),
                     error=f"Approval required (approval_id={aid}). Approve it, then resume the task.")

    def _execute(self, task_id: uuid.UUID) -> None:
        auth: AuthContext | None = None
        revoked = False
        with self._lock:
            lease: Any = self._active.get(task_id, {}).get("lease")
        try:
            with tenant_session(self._factory, None) as db:
                t = db.get(TasksTask, task_id)
                if t is None or t.status != "running":
                    return
                auth = service.live_auth(db, t)
                if auth is None:
                    revoked = True
                    auth = service.auth_for(t)
                snapshot: dict[str, Any] = dict(kind=t.kind, title=t.title, input=dict(t.input or {}), attempt=t.attempt,
                                checkpoint=t.checkpoint, budget=dict(t.budget or {}))
            if revoked:
                self._finish(task_id, TaskStatus.failed, error="Task owner is no longer active; execution refused")
                return
            with self._lock:
                entry = self._active[task_id]
                entry["auth"] = auth
                if snapshot["budget"].get("max_seconds"):
                    entry["deadline"] = utcnow() + timedelta(seconds=float(snapshot["budget"]["max_seconds"]))
                token: CancellationToken = entry["token"]
                deadline = entry["deadline"]
            kind = kinds.get_kind(snapshot["kind"])
            if kind is None:
                self._finish(task_id, TaskStatus.failed,
                             error=f"Task kind '{snapshot['kind']}' is not registered (denied by default)")
                return
            # ---- start gates: STOP, policy, budget, compute lease (all re-checked at start, not only at submit)
            try:
                with tenant_session(self._factory, auth.tenant_id) as db:
                    gates.assert_not_stopped(db, auth)
                    gates.require_allowed(
                        db, auth, f"task.run.{kind.kind}", str(task_id),
                        {"kind": kind.kind, "title": snapshot["title"],
                         "input_sha256": hashlib.sha256(json.dumps(
                             snapshot["input"], sort_keys=True, default=str).encode()).hexdigest()})
                    gates.check_budget(db, auth, task_id)
            except SystemStopped:
                self._finish(task_id, TaskStatus.paused, message="paused: system STOP engaged")
                return
            except ApprovalRequired as exc:
                self._await_approval(task_id, exc)
                return
            except AppError as exc:
                self._finish(task_id, TaskStatus.failed, error=f"{exc.code}: {exc.message}")
                return
            exec_ctx = ExecutionContext(auth, deadline=deadline, cancel=token, task_id=task_id,
                                        budget=BudgetEnvelope(**{k: v for k, v in snapshot["budget"].items()
                                                                 if k in BudgetEnvelope.model_fields}),
                                        trace_id=auth.request_id)
            emitter = TaskEmitter(self._factory, auth, task_id, exec_ctx)
            tctx = TaskContext(task_id=task_id, attempt=snapshot["attempt"], checkpoint=snapshot["checkpoint"])
            try:
                exec_ctx.check()
                meter = None
                if kind.compute_class:
                    reason = compute_wiring.place(self._factory, auth, exec_ctx, kind.kind, kind.compute_workload,
                                                  self.compute_wait)
                    emitter.log("info", f"compute placement: local ({reason})")
                    meter = compute_wiring.Meter.begin()
                raw = kind.handler(exec_ctx, tctx, snapshot["input"], emitter)
                if not isinstance(raw, dict):
                    raise TypeError("task handler must return a dict")
                result = json.loads(json.dumps(raw, default=str))
                if meter is not None:
                    result["compute"] = meter.finish("local", reason)
            except Cancelled:
                to = STOP_REASONS.get(token.reason or "", TaskStatus.cancelled)
                self._finish(task_id, to, message=f"stopped: {token.reason or 'cancelled'}",
                             error="deadline exceeded" if to == TaskStatus.failed else None)
            except SystemStopped:
                self._finish(task_id, TaskStatus.paused, message="paused: system STOP engaged")
            except ApprovalRequired as exc:
                self._await_approval(task_id, exc)
            except TimeoutError:
                self._finish(task_id, TaskStatus.failed, error="deadline exceeded")
            except AppError as exc:
                self._finish(task_id, TaskStatus.failed, error=f"{exc.code}: {exc.message}")
            except Exception as exc:  # noqa: BLE001 - recorded on the task + logged, never swallowed
                log.exception("task %s handler crashed", task_id)
                self._finish(task_id, TaskStatus.failed, error=f"{type(exc).__name__}: {exc}"[:500])
            else:
                extra: dict[str, Any] = {}
                if isinstance(result.get("model"), dict):
                    extra["model_info"] = result["model"]
                if isinstance(result.get("score"), int | float):
                    extra["score"] = float(result["score"])
                self._finish(task_id, TaskStatus.succeeded, result=result, **extra)
        except Exception:  # noqa: BLE001
            log.exception("task %s runner failure", task_id)
            self._finish(task_id, TaskStatus.failed, error="internal runner error")
        finally:
            if lease is not None and auth is not None:
                try:
                    with tenant_session(self._factory, auth.tenant_id) as db:
                        gates.release_lease(db, auth, lease)
                except Exception:  # noqa: BLE001
                    log.exception("task %s: releasing compute lease failed", task_id)
            with self._lock:
                self._active.pop(task_id, None)
            self._wake.set()
