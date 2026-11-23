"""Registers the tool gateway service and the builtin tools with the policy engine."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from ..contracts.protocols import SERVICE_TOOL_GATEWAY
from .service import ToolGateway


def install(app: FastAPI) -> None:
    gw = ToolGateway(app.state.settings)
    app.state.tool_gateway = gw
    registry.register_service(SERVICE_TOOL_GATEWAY, gw)
