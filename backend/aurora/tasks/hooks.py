"""Builds (via the engine factory), starts and stops the WorkflowEngine, registers built-in kinds and the `tasks` overview contributor."""

from __future__ import annotations

import logging

from fastapi import FastAPI

from .. import registry
from . import service
from .builtin import register_builtin_kinds
from .discovery import register_discovered_kinds
from .factory import WorkflowEngineUnavailable, create_engine

log = logging.getLogger("aurora.tasks")


def install(app: FastAPI) -> None:
    register_builtin_kinds()
    register_discovered_kinds()
    registry.register_overview_contributor("tasks", service.overview)


def on_startup(app: FastAPI) -> None:
    app.state.workflow_engine_error = None
    try:
        engine = create_engine(app.state.system_session_factory, getattr(app.state, "settings", None))
    except WorkflowEngineUnavailable as exc:  # never fall back to another engine; report it and refuse task API use
        log.error("tasks: %s", exc)
        app.state.workflow_engine = None
        app.state.workflow_engine_error = str(exc)
        return
    app.state.workflow_engine = engine
    engine.start()


def on_shutdown(app: FastAPI) -> None:
    engine = getattr(app.state, "workflow_engine", None)
    if engine is not None:
        engine.stop()
