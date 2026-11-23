"""Task kind `agent.workflow` (discovered by aurora.tasks)."""

from __future__ import annotations

from ..contracts.agent_graph import WORKFLOW_TASK_KIND
from ..contracts.common import Maturity, RiskLevel
from ..contracts.taskkinds import TaskKindSpec
from .runner import WorkflowTaskIn, run_workflow

KINDS: list[TaskKindSpec] = [
    TaskKindSpec(
        kind=WORKFLOW_TASK_KIND, handler=run_workflow,
        description="Bounded supervisor workflow (plan, delegate, collect, evaluate, synthesize) over roster agents",
        input_schema=WorkflowTaskIn.model_json_schema(), risk_level=RiskLevel.medium, maturity=Maturity.partial,
        input_model=WorkflowTaskIn, required_permission="agents:run")
]
