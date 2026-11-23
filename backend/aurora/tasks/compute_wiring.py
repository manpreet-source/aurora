"""Compute-class task kinds: placement through `aurora.compute` (limits, confidentiality, cloud availability) and
metering of the run. Handlers are trusted in-process module code, so only LOCAL placement can execute them; a cloud
placement needs a CloudGpuExecutor job (argv) and is reported as unavailable rather than faked."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from ..contracts.common import AuthContext
from ..contracts.compute import PlacementTarget, WorkloadIn
from ..contracts.intelligence import ExecutionContext
from ..errors import Unavailable
from . import gates

DEFAULT_WAIT_SECONDS = 30.0


@dataclass
class Meter:
    started: float
    cpu_started: float

    @classmethod
    def begin(cls) -> Meter:
        return cls(time.monotonic(), time.thread_time())

    def finish(self, placement: str, reason: str) -> dict[str, Any]:
        return {"placement": placement, "reason": reason, "wall_seconds": round(time.monotonic() - self.started, 4),
                "cpu_seconds": round(time.thread_time() - self.cpu_started, 4),
                "cost_usd": 0.0, "basis": "wall clock and handler-thread CPU time; local compute is unpriced"}


def place(session_factory: Any, auth: AuthContext, ctx: ExecutionContext, kind: str, hints: dict[str, Any],
          wait_seconds: float = DEFAULT_WAIT_SECONDS) -> str:
    """Return the placement reason when the workload may run locally now. `queue` waits (cancel-aware, bounded);
    `deny`, `cloud` (no in-process cloud executor) and an expired wait raise `Unavailable`."""
    from .runtime import tenant_session

    svc = gates._load("compute")
    if svc is None or not hasattr(svc, "decide"):
        return "compute module not loaded; no placement limits applied"
    hints = {k: v for k, v in hints.items() if k in WorkloadIn.model_fields and k != "kind"}
    workload = WorkloadIn(kind=kind, **hints)
    deadline = time.monotonic() + wait_seconds
    while True:
        with tenant_session(session_factory, auth.tenant_id) as db:
            decision = svc.decide(db, auth, workload)
        if decision.target == PlacementTarget.local:
            return decision.reason
        if decision.target == PlacementTarget.queue:
            if time.monotonic() >= deadline:
                raise Unavailable(f"compute capacity not available within {wait_seconds:.0f}s: {decision.reason}")
            ctx.cancel.wait(min(1.0, max(0.05, deadline - time.monotonic())))
            ctx.check()
            continue
        if decision.target == PlacementTarget.cloud:
            raise Unavailable("placement chose cloud, but tasks run in-process and no cloud job adapter exists "
                              f"for task kinds: {decision.reason}")
        raise Unavailable(f"compute placement denied: {decision.reason}")
