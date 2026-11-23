"""Registers the `compute` overview contributor."""

from __future__ import annotations

from fastapi import FastAPI

from ..registry import register_overview_contributor
from . import executors, service


def install(app: FastAPI) -> None:
    register_overview_contributor("compute", service.overview)


def on_shutdown(app: FastAPI) -> None:
    executors.shutdown_all()
