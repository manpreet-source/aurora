"""Task kind registry. Unknown kinds are rejected (deny by default)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.tasks import TaskContext, TaskKindOut
from .runtime import TaskEmitter

Handler = Callable[[ExecutionContext, TaskContext, dict[str, Any], TaskEmitter], dict[str, Any]]


@dataclass(frozen=True)
class TaskKind:
    kind: str
    handler: Handler
    description: str
    input_schema: dict[str, Any]
    risk_level: RiskLevel | str = RiskLevel.low
    maturity: Maturity | str = Maturity.implemented
    input_model: type[BaseModel] | None = None  # when set, input is validated + normalised at submit time
    compute_class: bool = False  # placed + metered through aurora.compute at start (see compute_wiring)
    compute_workload: dict[str, Any] = field(default_factory=dict)  # hints for compute.decide
    required_permission: str | None = None  # submitter must also hold it (checked at submit)

    def to_out(self) -> TaskKindOut:
        return TaskKindOut(kind=self.kind, description=self.description, input_schema=self.input_schema,
                           risk_level=str(self.risk_level), maturity=str(self.maturity))


_kinds: dict[str, TaskKind] = {}
_lock = threading.Lock()


def register_task_kind(k: TaskKind) -> None:
    with _lock:
        _kinds[k.kind] = k


def get_kind(kind: str) -> TaskKind | None:
    with _lock:
        return _kinds.get(kind)


def list_kinds() -> list[TaskKind]:
    with _lock:
        return sorted(_kinds.values(), key=lambda k: k.kind)


def unregister_task_kind(kind: str) -> None:  # tests
    with _lock:
        _kinds.pop(kind, None)
