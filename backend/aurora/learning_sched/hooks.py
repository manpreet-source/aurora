"""Creates the scheduler object (always, so status can be reported) and starts its loop only when active."""

from __future__ import annotations

import logging

from fastapi import FastAPI

from .scheduler import Scheduler

log = logging.getLogger("aurora.learning_sched")


def install(app: FastAPI) -> None:
    settings = getattr(app.state, "settings", None)
    app.state.learning_scheduler = Scheduler(
        factory=app.state.system_session_factory,
        tick_seconds=float(getattr(settings, "scheduler_tick_seconds", 30.0)),
        engine_getter=lambda: getattr(app.state, "workflow_engine", None))


def on_startup(app: FastAPI) -> None:
    settings = getattr(app.state, "settings", None)
    if settings is not None and settings.scheduler_active:
        app.state.learning_scheduler.start()
        log.info("learning scheduler started")


def on_shutdown(app: FastAPI) -> None:
    sched = getattr(app.state, "learning_scheduler", None)
    if sched is not None:
        sched.stop()
