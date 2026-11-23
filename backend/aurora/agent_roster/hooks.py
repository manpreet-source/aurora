"""Registers the `agent_runtime` service (consumed by agent_graph, discovery, innovation, eval_bench)."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from ..contracts.protocols import SERVICE_AGENT_RUNTIME
from . import service


def install(app: FastAPI) -> None:
    registry.register_service(SERVICE_AGENT_RUNTIME, service.RUNTIME)
