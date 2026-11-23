"""evo_release lifecycle hooks: registers the ActiveConfigReader service and the config release targets."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import PLUGIN_CONFIG_TARGET, SERVICE_ACTIVE_CONFIG
from ..registry import register_plugin, register_service
from . import service
from .targets import TARGETS


def install(app: FastAPI) -> None:
    register_service(SERVICE_ACTIVE_CONFIG, service.ActiveConfigReaderImpl())
    for t, impl in TARGETS.items():
        register_plugin(PLUGIN_CONFIG_TARGET, t.value, impl)
