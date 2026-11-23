"""Registers robotics adapters (plugin `robotics_adapter`) and the overview contributor."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import PLUGIN_ROBOTICS_ADAPTER
from ..registry import register_overview_contributor, register_plugin
from . import service
from .adapters import builtin_adapters


def install(app: FastAPI) -> None:
    for a in builtin_adapters():
        register_plugin(PLUGIN_ROBOTICS_ADAPTER, a.name, a)
    register_overview_contributor("robotics", service.overview_section)
