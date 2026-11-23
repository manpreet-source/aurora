"""Registers built-in providers/rerankers and the `embeddings` service."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from ..contracts.protocols import PLUGIN_EMBEDDING_PROVIDER, PLUGIN_RERANKER, SERVICE_EMBEDDINGS
from . import providers, service


def install(app: FastAPI) -> None:
    service.configure(app.state.settings)
    registry.register_plugin(PLUGIN_EMBEDDING_PROVIDER, providers.LOCAL_HASH_NAME, providers.LocalHashProvider())
    registry.register_plugin(PLUGIN_EMBEDDING_PROVIDER, providers.ST_NAME, providers.SentenceTransformersProvider())
    registry.register_plugin(PLUGIN_RERANKER, providers.LEXICAL_RERANKER, providers.LexicalCrossReranker())
    registry.register_plugin(PLUGIN_RERANKER, "st-cross-encoder", providers.CrossEncoderReranker())
    registry.register_service(SERVICE_EMBEDDINGS, service.EmbeddingServiceImpl())
