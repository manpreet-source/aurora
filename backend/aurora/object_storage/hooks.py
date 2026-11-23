"""Registers the `object_store` service and the `storage` overview contributor."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import SERVICE_OBJECT_STORE
from ..registry import register_overview_contributor, register_service
from . import service


def install(app: FastAPI) -> None:
    register_service(SERVICE_OBJECT_STORE, service.configure(app.state.settings))
    register_overview_contributor("storage", service.overview)
