"""Task-kind discovery seam (Phase 2-9).

Every module that needs asynchronous / durable work ships `aurora/<module>/task_kinds.py` exporting

    KINDS: list[TaskKindSpec]

`aurora.tasks` (task_wiring owner) calls `discover_task_kinds()` at startup and registers each spec with its existing
`register_task_kind`, adapting `TaskKindSpec` -> `tasks.kinds.TaskKind`. Module owners NEVER import `aurora.tasks`
themselves to register kinds and never edit `aurora/tasks/**`.

Rules for a kind: name = `<module>.<verb>` (e.g. `documents.ingest`, `agent.workflow`, `eval.run`); the handler is sync,
polls `ctx.check()` between units of work, persists resumable state with `emit.checkpoint(...)`, opens its own DB
sessions via `emit.session()`, and returns a JSON-serialisable dict. A handler for work that is a stand-in sets
`"simulated": true` in its result. `compute_class=True` kinds are executed through `aurora.compute` (budget + limits +
metering; wired by task_wiring).
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from .common import Maturity, RiskLevel
from .intelligence import ExecutionContext
from .tasks import TaskContext

log = logging.getLogger("aurora.contracts.taskkinds")


class TaskEmitterLike(Protocol):
    """Subset of `aurora.tasks.runtime.TaskEmitter` that handlers may use."""

    task_id: Any

    def progress(self, value: float, message: str | None = None) -> None: ...
    def log(self, level: str, message: str) -> None: ...
    def step(self, index: int, name: str, status: str = "running", detail: str | None = None) -> None: ...
    def checkpoint(self, data: dict[str, Any]) -> None: ...
    def session(self) -> Any: ...  # context manager -> tenant-scoped Session


TaskHandler = Callable[[ExecutionContext, TaskContext, dict[str, Any], TaskEmitterLike], dict[str, Any]]


@dataclass(frozen=True)
class TaskKindSpec:
    kind: str
    handler: TaskHandler
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    risk_level: RiskLevel | str = RiskLevel.low
    maturity: Maturity | str = Maturity.implemented
    input_model: type[BaseModel] | None = None  # validated at submit time when set
    compute_class: bool = False  # True: run through aurora.compute ComputeExecutor (budget/limits/metering)
    compute_workload: dict[str, Any] = field(default_factory=dict)  # hints for compute.decide (e.g. {"kind": "cpu"})
    required_permission: str | None = None  # submitter must hold it (in addition to tasks:create)


# Modules that may export task kinds (names from aurora.modules.MODULES). Kept explicit so discovery is deny-by-default.
TASK_KIND_MODULES: tuple[str, ...] = (
    "embeddings", "documents", "consolidation", "knowledge_graph", "learning_sched", "learning_validation",
    "learning_reports", "eval_bench", "evo_pipeline", "evo_release", "training", "experiments", "discovery",
    "sim_core", "innovation", "quantum", "agent_graph", "research_lab", "research_reports", "sandbox", "backups",
    "notifications", "cognitive",
)


def discover_task_kinds(modules: tuple[str, ...] = TASK_KIND_MODULES) -> list[TaskKindSpec]:
    """Import `aurora.<m>.task_kinds` for each module; a missing file is fine, an import error is logged and skipped."""
    out: list[TaskKindSpec] = []
    seen: set[str] = set()
    for m in modules:
        name = f"aurora.{m}.task_kinds"
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name and (name == exc.name or name.startswith(exc.name + ".")):
                continue
            log.error("task kinds of %s failed to import: %s", m, exc)
            continue
        except Exception as exc:  # noqa: BLE001
            log.error("task kinds of %s failed to import: %s: %s", m, type(exc).__name__, exc)
            continue
        for spec in getattr(mod, "KINDS", []):
            if not isinstance(spec, TaskKindSpec):
                log.error("%s.KINDS contains a non-TaskKindSpec", name)
                continue
            if "." not in spec.kind:
                log.warning("task kind %r from %s should be '<module>.<verb>'", spec.kind, m)
            if spec.kind in seen:
                log.error("duplicate task kind %r (from %s); skipped", spec.kind, m)
                continue
            seen.add(spec.kind)
            out.append(spec)
    return out
