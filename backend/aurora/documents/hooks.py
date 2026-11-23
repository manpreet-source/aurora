"""Registers the `documents` overview contributor and its `embedding_source` plugin."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from ..embeddings.service import PLUGIN_EMBEDDING_SINK, PLUGIN_EMBEDDING_SOURCE
from ..registry import register_overview_contributor
from . import service


def install(app: FastAPI) -> None:
    register_overview_contributor("documents", service.overview_section)
    registry.register_plugin(PLUGIN_EMBEDDING_SOURCE, "documents", service.embedding_source)
    registry.register_plugin(PLUGIN_EMBEDDING_SINK, "documents", service.embedding_sink)
