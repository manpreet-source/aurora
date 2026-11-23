"""ModuleRegistry: registration, deterministic init order, timed lifecycle, failure isolation, guarded execute()."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from sqlalchemy.orm import Session

from ..audit import service as audit_service
from ..budgets import service as budget_service
from ..clock import utcnow
from ..contracts.budgets import BudgetEnvelope
from ..contracts.common import AuthContext
from ..contracts.intelligence import (
    CancellationToken,
    Cancelled,
    ExecutionContext,
    IntelligenceModule,
    ModuleHealth,
    ModuleRequest,
    ModuleResult,
)
from ..contracts.security import StopScope
from ..errors import AppError, BudgetExceeded, Conflict, Forbidden, NotFound, SystemStopped, Unavailable
from ..security import service as security_service

log = logging.getLogger("aurora.intelligence")

State = Literal["registered", "ready", "failed", "stopped"]
_NAME_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
AUDIT_ACTION = "intelligence.execute"


class DuplicateModule(Conflict):
    code = "duplicate_module"


class DeadlineExceeded(AppError):
    status_code, code = 504, "deadline_exceeded"


class ExecutionCancelled(Conflict):
    code = "cancelled"


class ModuleFailed(AppError):
    status_code, code = 502, "module_failed"


@dataclass
class ModuleEntry:
    module: IntelligenceModule
    config: dict[str, Any]
    priority: int
    permission: str | None
    state: State = "registered"
    error: str | None = None
    registered_at: datetime = field(default_factory=utcnow)
    initialized_at: datetime | None = None
    executions: int = 0
    failures: int = 0


class LifecycleTimeout(TimeoutError):
    pass


def _call_with_timeout(fn: Callable[[], Any], timeout: float | None, label: str) -> Any:
    """Run fn in a daemon thread; raise LifecycleTimeout if it does not finish. A hung module cannot block the app."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised in caller thread
            box["error"] = exc

    t = threading.Thread(target=run, name=f"intelligence-{label}", daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise LifecycleTimeout(f"{label} timed out after {timeout}s")
    if "error" in box:
        raise box["error"]
    return box.get("value")


class ModuleRegistry:
    def __init__(self, *, lifecycle_timeout: float = 10.0, cancel_grace: float = 1.0) -> None:
        self.lifecycle_timeout = lifecycle_timeout
        self.cancel_grace = cancel_grace
        self._entries: dict[str, ModuleEntry] = {}
        self._lock = threading.RLock()

    # ------------------------------------------------------------- registration
    def register(self, module: IntelligenceModule, *, config: dict[str, Any] | None = None, priority: int = 100,
                 permission: str | None = None) -> None:
        """permission: extra permission callers need to execute this module (in addition to being authenticated)."""
        if not isinstance(module, IntelligenceModule):
            raise TypeError("module does not implement the IntelligenceModule protocol")
        name = module.name
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise ValueError(f"invalid module name {name!r}")
        with self._lock:
            if name in self._entries:
                raise DuplicateModule(f"module {name!r} is already registered")
            self._entries[name] = ModuleEntry(module, dict(config or {}), priority, permission)

    def unregister(self, name: str) -> None:
        """Remove a module; a ready module is shut down first (failures are isolated)."""
        with self._lock:
            entry = self._entries.pop(name, None)
        if entry is None:
            raise NotFound(f"module {name!r} is not registered")
        if entry.state == "ready":
            self._shutdown_entry(name, entry)

    def names(self) -> list[str]:
        """Deterministic order: (priority, name)."""
        with self._lock:
            return [n for n, _ in self._ordered()]

    def _ordered(self) -> list[tuple[str, ModuleEntry]]:
        return sorted(self._entries.items(), key=lambda kv: (kv[1].priority, kv[0]))

    def get(self, name: str) -> ModuleEntry:
        with self._lock:
            entry = self._entries.get(name)
        if entry is None:
            raise NotFound(f"module {name!r} is not registered")
        return entry

    # ------------------------------------------------------------- lifecycle
    def initialize_all(self) -> None:
        with self._lock:
            items = self._ordered()
        for name, entry in items:
            if entry.state in ("registered", "failed"):
                self._initialize_entry(name, entry)

    def initialize(self, name: str) -> ModuleEntry:
        entry = self.get(name)
        self._initialize_entry(name, entry)
        return entry

    def _initialize_entry(self, name: str, entry: ModuleEntry) -> None:
        try:
            _call_with_timeout(lambda: entry.module.initialize(dict(entry.config)), self.lifecycle_timeout,
                               f"{name}.initialize")
        except Exception as exc:  # noqa: BLE001 - isolation: a bad module must not crash the app
            entry.state, entry.error = "failed", f"{type(exc).__name__}: {exc}"
            log.error("intelligence module %s failed to initialize: %s", name, entry.error)
            return
        entry.state, entry.error, entry.initialized_at = "ready", None, utcnow()

    def health(self, name: str) -> ModuleHealth:
        entry = self.get(name)
        if entry.state == "failed":
            return ModuleHealth(status="down", detail=entry.error or "failed")
        if entry.state != "ready":
            return ModuleHealth(status="planned", detail=f"state={entry.state}")
        try:
            h = _call_with_timeout(entry.module.health_check, self.lifecycle_timeout, f"{name}.health_check")
            if not isinstance(h, ModuleHealth):
                raise TypeError("health_check must return ModuleHealth")
            return h
        except Exception as exc:  # noqa: BLE001
            return ModuleHealth(status="down", detail=f"health_check failed: {type(exc).__name__}: {exc}")

    def shutdown_all(self) -> None:
        """Reverse init order; every module gets its shutdown even if others fail."""
        with self._lock:
            items = list(reversed(self._ordered()))
        for name, entry in items:
            if entry.state == "ready":
                self._shutdown_entry(name, entry)

    def _shutdown_entry(self, name: str, entry: ModuleEntry) -> None:
        try:
            _call_with_timeout(entry.module.shutdown, self.lifecycle_timeout, f"{name}.shutdown")
            entry.state = "stopped"
        except Exception as exc:  # noqa: BLE001
            entry.state, entry.error = "failed", f"shutdown: {type(exc).__name__}: {exc}"
            log.error("intelligence module %s failed to shut down: %s", name, entry.error)

    # ------------------------------------------------------------- introspection
    def snapshot(self, *, with_health: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            items = self._ordered()
        out: list[dict[str, Any]] = []
        for name, e in items:
            h = self.health(name) if with_health else None
            out.append({
                "name": name, "version": str(getattr(e.module, "version", "")),
                "maturity": getattr(e.module, "maturity", None), "state": e.state, "error": e.error,
                "health": h.status if h else None, "health_detail": h.detail if h else "",
                "required_permission": e.permission, "executions": e.executions, "failures": e.failures,
            })
        return out

    # ------------------------------------------------------------- guarded execution
    def execute(self, db: Session, auth: AuthContext, name: str, request: ModuleRequest, *,
                deadline: datetime | None = None, budget: BudgetEnvelope | None = None,
                cancel: CancellationToken | None = None, task_id: Any = None,
                permission: str | None = None) -> ModuleResult:
        """Check permission, STOP, deadline, cancellation and budget BEFORE delegating; audit every attempt."""
        entry = self.get(name)
        cancel = cancel or CancellationToken()
        budget = budget or BudgetEnvelope()
        started = time.monotonic()
        details: dict[str, Any] = {"operation": request.operation, "module_version": str(entry.module.version)}
        outcome = "failure"
        try:
            try:
                result = self._guarded(db, auth, name, entry, request, deadline, budget, cancel, task_id, permission,
                                       details)
            except (Forbidden, SystemStopped, BudgetExceeded, Unavailable, DeadlineExceeded, ExecutionCancelled) as exc:
                outcome, details["error"] = "denied", exc.code
                raise
            except AppError as exc:
                details["error"] = exc.code
                raise
            outcome = "success"
            return result
        finally:
            details["duration_ms"] = round((time.monotonic() - started) * 1000, 1)
            self._audit(db, auth, name, outcome, details)

    def _guarded(self, db: Session, auth: AuthContext, name: str, entry: ModuleEntry, request: ModuleRequest,
                 deadline: datetime | None, budget: BudgetEnvelope, cancel: CancellationToken, task_id: Any,
                 permission: str | None, details: dict[str, Any]) -> ModuleResult:
        if entry.state != "ready":
            raise Unavailable(f"module {name!r} is not ready", details={"state": entry.state})
        for perm in dict.fromkeys(p for p in (entry.permission, permission) if p):
            if not auth.can(perm):
                raise Forbidden("Missing permission", details={"required": [perm]}, code="permission_denied")
        security_service.assert_not_stopped(db, auth, StopScope.tasks)
        if cancel.is_cancelled:
            raise ExecutionCancelled(cancel.reason or "cancelled")
        if deadline is not None and utcnow() >= deadline:
            raise DeadlineExceeded("deadline exceeded before execution")
        if budget.max_tokens is not None and budget.used_tokens >= budget.max_tokens:
            raise BudgetExceeded("Budget envelope exhausted", details={"dimension": "tokens"})
        if budget.max_cost_usd is not None and budget.used_cost_usd >= budget.max_cost_usd:
            raise BudgetExceeded("Budget envelope exhausted", details={"dimension": "cost_usd"})
        budget_service.check(db, auth, task_id=task_id if _is_uuid(task_id) else None)

        ctx = ExecutionContext(auth, deadline=deadline, budget=budget, cancel=cancel, task_id=task_id,
                               trace_id=auth.request_id)
        entry.executions += 1
        try:
            result = self._run(entry, ctx, request, name)
        except AppError:
            entry.failures += 1
            raise
        except Exception as exc:  # noqa: BLE001 - module bugs surface as a controlled error
            entry.failures += 1
            log.error("intelligence module %s execute failed: %s", name, exc)
            raise ModuleFailed(f"module {name!r} failed", details={"type": type(exc).__name__}) from exc
        if not isinstance(result, ModuleResult):
            entry.failures += 1
            raise ModuleFailed(f"module {name!r} returned an invalid result")

        details.update(simulated=result.simulated, prompt_tokens=result.prompt_tokens,
                       completion_tokens=result.completion_tokens, cost_usd=result.cost_usd)
        tokens = result.prompt_tokens + result.completion_tokens
        budget.used_tokens += tokens
        budget.used_cost_usd += result.cost_usd
        if tokens or result.cost_usd:
            budget_service.record_usage(db, auth, tokens=tokens, cost_usd=result.cost_usd,
                                        seconds=0.0, task_id=task_id if _is_uuid(task_id) else None)
            db.commit()  # real usage is kept even if the envelope check below rejects the result
        if ((budget.max_tokens is not None and budget.used_tokens > budget.max_tokens)
                or (budget.max_cost_usd is not None and budget.used_cost_usd > budget.max_cost_usd)):
            raise BudgetExceeded("Module exceeded its budget envelope", details={"module": name})
        return result

    def _run(self, entry: ModuleEntry, ctx: ExecutionContext, request: ModuleRequest, name: str) -> ModuleResult:
        box: dict[str, Any] = {}

        def work() -> None:
            try:
                box["value"] = entry.module.execute(ctx, request)
            except BaseException as exc:  # noqa: BLE001
                box["error"] = exc

        t = threading.Thread(target=work, name=f"intelligence-exec-{name}", daemon=True)
        t.start()
        cancel_seen: float | None = None
        while t.is_alive():
            t.join(0.02)
            if not t.is_alive():
                break
            if ctx.deadline is not None and utcnow() >= ctx.deadline:
                ctx.cancel.cancel("deadline exceeded")
                t.join(self.cancel_grace)
                raise DeadlineExceeded("deadline exceeded during execution")
            if ctx.cancel.is_cancelled:
                cancel_seen = cancel_seen or time.monotonic()
                if time.monotonic() - cancel_seen > self.cancel_grace:
                    raise ExecutionCancelled(ctx.cancel.reason or "cancelled")
        err = box.get("error")
        if isinstance(err, Cancelled):
            raise ExecutionCancelled(str(err)) from err
        if isinstance(err, TimeoutError):
            raise DeadlineExceeded(str(err)) from err
        if err is not None:
            raise err
        return box["value"]

    def _audit(self, db: Session, auth: AuthContext, name: str, outcome: str, details: dict[str, Any]) -> None:
        try:
            if outcome != "success":
                db.rollback()
            audit_service.record(db, auth, AUDIT_ACTION, resource_type="intelligence_module", resource_id=name,
                                 outcome=outcome, details=details)
            db.commit()
        except Exception:  # noqa: BLE001 - never mask the real result; but make the loss visible
            log.exception("failed to audit intelligence execution of %s", name)
            db.rollback()


def _is_uuid(v: Any) -> bool:
    return isinstance(v, uuid.UUID)
