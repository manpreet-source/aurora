"""Registers the sandbox service and its backends."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from ..contracts.protocols import PLUGIN_SANDBOX_BACKEND, SERVICE_SANDBOX
from .service import SandboxService


def install(app: FastAPI) -> None:
    svc = SandboxService(app.state.settings)
    app.state.sandbox_service = svc
    registry.register_service(SERVICE_SANDBOX, svc)
    registry.register_plugin(PLUGIN_SANDBOX_BACKEND, svc.subprocess.name, svc.subprocess)
    registry.register_plugin(PLUGIN_SANDBOX_BACKEND, svc.container.name, svc.container)
