"""Registers the `conversations` overview contributor."""

from __future__ import annotations

from fastapi import FastAPI

from ..registry import register_overview_contributor
from . import service


def install(app: FastAPI) -> None:
    register_overview_contributor("conversations", service.overview)
