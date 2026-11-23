"""Creates app.state.intelligence and drives module lifecycle with the app. Registers nothing by itself."""

from __future__ import annotations

import logging

from fastapi import FastAPI

from .registry import ModuleRegistry

log = logging.getLogger("aurora.intelligence")


def get_registry(app: FastAPI) -> ModuleRegistry:
    reg = getattr(app.state, "intelligence", None)
    if reg is None:
        reg = app.state.intelligence = ModuleRegistry()
    return reg


def install(app: FastAPI) -> None:
    get_registry(app)


def on_startup(app: FastAPI) -> None:
    get_registry(app).initialize_all()


def on_shutdown(app: FastAPI) -> None:
    get_registry(app).shutdown_all()
