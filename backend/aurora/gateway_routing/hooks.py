"""Registers overview contributors `models` and `usage_24h`, and exposes the entry points on app.state."""

from __future__ import annotations

from fastapi import FastAPI

from aurora import registry

from . import invoke, service


def install(app: FastAPI) -> None:
    registry.register_overview_contributor("models", service.overview_models)
    registry.register_overview_contributor("usage_24h", service.overview_usage_24h)
    app.state.gateway = invoke  # complete(...) / stream(...) for modules wired through app.state
