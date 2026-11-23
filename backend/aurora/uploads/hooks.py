"""Binds the app settings to the uploads service (needed by the contract-signature helpers)."""

from __future__ import annotations

from fastapi import FastAPI

from . import service
from .limit import UploadBodyLimitMiddleware


def install(app: FastAPI) -> None:
    service.configure(app.state.settings)
    app.add_middleware(UploadBodyLimitMiddleware, max_bytes=app.state.settings.max_upload_bytes)
