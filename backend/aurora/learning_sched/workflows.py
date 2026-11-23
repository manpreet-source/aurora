"""Workflow definitions: built-in daily/weekly/monthly set + `learning_workflow` plugins. Availability is live."""

from __future__ import annotations

from .. import registry
from ..contracts.learning_sched import Cadence, WorkflowDefOut
from ..contracts.protocols import PLUGIN_LEARNING_WORKFLOW, LearningWorkflowSpec

BUILTIN: tuple[LearningWorkflowSpec, ...] = (
    LearningWorkflowSpec(key="daily.source_scan", label="Daily source scan", cadence_hint="daily",
                         task_kind="learning.source_scan",
                         description="Maintenance scan of stored knowledge candidates: enforces retention, counts the "
                                     "review backlog. Does not contact external sources."),
    LearningWorkflowSpec(key="daily.report", label="Daily learning report", cadence_hint="daily",
                         task_kind="learning.report", description="Generate the daily learning report from stored records.",
                         default_params={"period": "daily"}),
    LearningWorkflowSpec(key="weekly.consolidation", label="Weekly consolidation", cadence_hint="weekly",
                         task_kind="consolidation.scheduled",
                         description="Near-duplicate / contradiction detection. Dry-run by default (report only).",
                         default_params={"dry_run": True}),
    LearningWorkflowSpec(key="weekly.report", label="Weekly learning report", cadence_hint="weekly",
                         task_kind="learning.report", description="Generate the weekly learning report.",
                         default_params={"period": "weekly"}),
    LearningWorkflowSpec(key="monthly.benchmark", label="Monthly benchmark", cadence_hint="monthly",
                         task_kind="eval.scheduled",
                         description="Run available benchmark suites (params.suite_keys narrows); scores only from "
                                     "executed items; unavailable suites are reported, not faked."),
    LearningWorkflowSpec(key="monthly.report", label="Monthly learning report", cadence_hint="monthly",
                         task_kind="learning.report", description="Generate the monthly learning report.",
                         default_params={"period": "monthly"}),
)


def kind_registered(task_kind: str) -> bool:
    try:
        from ..tasks import kinds
    except Exception:  # noqa: BLE001 - task engine module not loaded
        return False
    return kinds.get_kind(task_kind) is not None


def specs() -> dict[str, LearningWorkflowSpec]:
    out = {s.key: s for s in BUILTIN}
    for impl in registry.list_plugins(PLUGIN_LEARNING_WORKFLOW).values():
        if isinstance(impl, LearningWorkflowSpec) and impl.key not in out:
            out[impl.key] = impl
    return out


def _cadence(hint: str) -> Cadence:
    return Cadence(hint) if hint in Cadence._value2member_map_ else Cadence.manual


def definitions() -> list[WorkflowDefOut]:
    out: list[WorkflowDefOut] = []
    for s in specs().values():
        ok = kind_registered(s.task_kind)
        out.append(WorkflowDefOut(
            key=s.key, label=s.label, cadence_hint=_cadence(s.cadence_hint), task_kind=s.task_kind,
            description=s.description, default_params=dict(s.default_params), available=ok,
            unavailable_reason=None if ok else f"task kind '{s.task_kind}' is not registered (its module is not loaded)"))
    return out


def resolve(workflow: str) -> tuple[str, dict[str, object]]:
    """(task_kind, default_params) for a workflow key or a directly registered task kind; KeyError when unknown."""
    s = specs().get(workflow)
    if s is not None:
        return s.task_kind, dict(s.default_params)
    if kind_registered(workflow):
        return workflow, {}
    raise KeyError(workflow)
