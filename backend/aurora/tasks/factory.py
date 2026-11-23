"""WorkflowEngine factory. Selection: `settings.workflow_engine` if config defines it, else env AURORA_WORKFLOW_ENGINE,
else 'db'. Unknown or unavailable engines raise; there is NEVER a silent fallback to the DB engine."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from ..contracts.tasks import WorkflowEngine

ENV_VAR = "AURORA_WORKFLOW_ENGINE"
KNOWN = ("db", "temporal")


class WorkflowEngineUnavailable(RuntimeError):
    """The configured workflow engine cannot be constructed."""


def engine_name(settings: Any | None = None) -> str:
    raw = getattr(settings, "workflow_engine", None) or os.environ.get(ENV_VAR) or "db"
    return str(raw).strip().lower()


def create_engine(session_factory: sessionmaker[Session], settings: Any | None = None) -> WorkflowEngine:
    name = engine_name(settings)
    if name == "db":
        from .engine import DbWorkflowEngine

        return DbWorkflowEngine(session_factory)
    if name == "temporal":
        raise WorkflowEngineUnavailable(
            f"{ENV_VAR}=temporal is not implemented: no Temporal adapter ships in this build (temporalio is not "
            "installed and no TemporalWorkflowEngine exists). Refusing to fall back to the DB engine; "
            "set AURORA_WORKFLOW_ENGINE=db or implement the adapter (see docs/TECHNOLOGY_DECISION_RECORDS.md TDR-09).")
    raise WorkflowEngineUnavailable(f"Unknown {ENV_VAR}={name!r}; expected one of {', '.join(KNOWN)}")
