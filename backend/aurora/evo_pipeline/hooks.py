"""Exposes the pipeline service via the registry so later modules (evo_release) can reach it without imports."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from . import service

SERVICE_EVO_PIPELINE = "evo_pipeline"


def install(app: FastAPI) -> None:
    registry.register_service(SERVICE_EVO_PIPELINE, service)
