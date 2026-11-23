"""Registers the `simulation_engine` service."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import SERVICE_SIMULATION
from ..registry import register_service
from .engine import Engine


def install(app: FastAPI) -> None:
    register_service(SERVICE_SIMULATION, Engine())
