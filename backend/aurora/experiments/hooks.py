"""Registers the built-in `simulation` executor and the `experiments` overview section."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..contracts.protocols import PLUGIN_EXPERIMENT_EXECUTOR
from . import service
from .executors import SimulationExecutor


def _overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    p = service.progress(db, ctx)
    return {"total": p.total, "ongoing": p.ongoing, "completed": p.completed, "failed": p.failed,
            "reproducible": p.reproducible}


def install(app: FastAPI) -> None:
    registry.register_plugin(PLUGIN_EXPERIMENT_EXECUTOR, "simulation", SimulationExecutor())
    registry.register_overview_contributor("experiments", _overview)
