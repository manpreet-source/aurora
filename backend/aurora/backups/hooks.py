"""Gives the service (and the task kind) this app's settings."""

from __future__ import annotations

from fastapi import FastAPI

from . import service


def install(app: FastAPI) -> None:
    service.configure(app.state.settings)
