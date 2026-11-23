"""Registers the `integrations` overview contributor."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..registry import register_overview_contributor
from . import service


def install(app: FastAPI) -> None:
    def contribute(db: Session, ctx: AuthContext) -> dict[str, Any]:
        return service.overview(db, ctx, app.state.settings)

    register_overview_contributor("integrations", contribute)
