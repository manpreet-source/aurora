"""embeddings contract: pluggable embedding providers, rerankers, vector bookkeeping, re-embed job."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class EmbeddingKind(StrEnum):
    openai_compatible = "openai_compatible"  # /embeddings via a gateway provider
    local_hash = "local_hash"  # deterministic hashed n-gram, NOT neural; always available; labelled
    sentence_transformers = "sentence_transformers"  # only if installed (it is not by default)


class EmbeddingProviderOut(Schema):
    name: str
    kind: EmbeddingKind
    model: str
    dim: int | None  # None when unknown until first call
    version: str  # bumps when the model/preprocessing changes; stored with every vector
    availability: Availability
    neural: bool  # False for local_hash
    detail: str = ""


class EmbedIn(RequestSchema):
    texts: list[str] = Field(min_length=1, max_length=64)
    provider: str | None = None  # default = configured default provider
    include_vectors: bool = False


class EmbedOut(Schema):
    provider: str
    model: str
    dim: int
    version: str
    neural: bool
    count: int
    vectors: list[list[float]] | None = None  # only when include_vectors


class RerankIn(RequestSchema):
    query: str = Field(min_length=1, max_length=2000)
    candidates: list[str] = Field(min_length=1, max_length=200)
    reranker: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=200)


class RerankItem(Schema):
    index: int
    score: float
    text: str


class RerankOut(Schema):
    reranker: str  # e.g. lexical-cross-v1 (fallback) -- labelled, not a neural cross-encoder
    neural: bool
    items: list[RerankItem]


class VectorStatRow(Schema):
    owner_module: str  # memory | documents | knowledge_graph
    provider: str
    model: str
    dim: int
    version: str
    count: int


class VectorStatsOut(Schema):
    rows: list[VectorStatRow]
    total: int
    stale: int  # vectors whose (model, version) differs from the current default


class ReembedIn(RequestSchema):
    target_provider: str
    owner_module: str = "memory"  # memory | documents
    only_stale: bool = True
    batch_size: int = Field(default=32, ge=1, le=256)


class PgvectorSpecOut(Schema):
    extension: str = "vector"
    column_type: str  # e.g. "vector(384)"
    index_ddl: str
    applied: bool = False  # Postgres/pgvector is never executed in this repo's tests => always False here
    note: str
