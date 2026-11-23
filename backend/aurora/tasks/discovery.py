"""Adopts module-exported `TaskKindSpec`s (contracts.taskkinds) into the task kind registry."""

from __future__ import annotations

import logging

from ..contracts.taskkinds import TASK_KIND_MODULES, TaskKindSpec, discover_task_kinds
from .kinds import TaskKind, get_kind, register_task_kind

log = logging.getLogger("aurora.tasks.discovery")


def adapt(spec: TaskKindSpec) -> TaskKind:
    return TaskKind(spec.kind, spec.handler, spec.description, spec.input_schema,  # type: ignore[arg-type]
                    spec.risk_level, spec.maturity, spec.input_model, spec.compute_class,
                    dict(spec.compute_workload), spec.required_permission)


def register_discovered_kinds(modules: tuple[str, ...] = TASK_KIND_MODULES) -> list[str]:
    """Register every discovered kind. A kind already registered (built-in or earlier module) is never overwritten."""
    added: list[str] = []
    for spec in discover_task_kinds(modules):
        existing = get_kind(spec.kind)
        if existing is not None:
            if existing.handler is spec.handler:  # same module re-installed (several apps in one process)
                continue
            log.error("task kind %r already registered; module definition ignored", spec.kind)
            continue
        register_task_kind(adapt(spec))
        added.append(spec.kind)
    return added
