"""security lifecycle hooks."""

from __future__ import annotations

from fastapi import FastAPI

from ..registry import register_overview_contributor
from . import service


def install(app: FastAPI) -> None:
    register_overview_contributor("security", service.overview_section)


def on_startup(app: FastAPI) -> None:
    service.clear_stop_cache()
