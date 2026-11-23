"""Module hooks: hand app settings to the key vault."""

from __future__ import annotations

from fastapi import FastAPI

from . import vault


def install(app: FastAPI) -> None:
    vault.configure(app.state.settings)
