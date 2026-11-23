"""Extends the `memory` overview section with duplicate/contradiction counts (module order: memory installs first)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..contracts.memory import EMBEDDING_MODEL
from . import service


def install(app: FastAPI) -> None:
    base = registry.overview_contributors().get("memory")
    if base is None:
        return

    def memory_section(db: Session, ctx: AuthContext) -> dict[str, Any]:
        out = dict(base(db, ctx))
        out.update(service.counts(db, ctx))
        # stored vectors are the local hashing embedding unless a neural provider is configured (not asserted here)
        out.update({"embedding_model": EMBEDDING_MODEL, "neural_embeddings": False})
        return out

    registry.register_overview_contributor("memory", memory_section)
