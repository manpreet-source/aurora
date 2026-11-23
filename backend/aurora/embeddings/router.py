"""Embeddings routes (docs/CONTRACT.md, embeddings table)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, TaskRefOut
from ..contracts.embeddings import (
    EmbeddingProviderOut,
    EmbedIn,
    EmbedOut,
    PgvectorSpecOut,
    ReembedIn,
    RerankIn,
    RerankOut,
    VectorStatsOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["embeddings"])
_read = require_permissions("embeddings:read")
_manage = require_permissions("embeddings:manage")


@router.get("/embeddings/providers", response_model=list[EmbeddingProviderOut])
def providers(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[EmbeddingProviderOut]:
    return service.list_providers(db, ctx)


@router.post("/embeddings/embed", response_model=EmbedOut)
def embed(body: EmbedIn, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> EmbedOut:
    return service.embed_out(db, ctx, body.texts, body.provider, body.include_vectors)


@router.post("/embeddings/rerank", response_model=RerankOut)
def rerank(body: RerankIn, ctx: AuthContext = Depends(_read)) -> RerankOut:
    return service.rerank_out(body.query, body.candidates, body.reranker, body.top_k)


@router.get("/embeddings/stats", response_model=VectorStatsOut)
def stats(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> VectorStatsOut:
    return service.stats(db, ctx)


@router.post("/embeddings/reembed", response_model=TaskRefOut, status_code=202)
def reembed(body: ReembedIn, request: Request, ctx: AuthContext = Depends(_manage),
            db: Session = Depends(get_tenant_db)) -> TaskRefOut:
    out = service.start_reembed(db, ctx, body, getattr(request.app.state, "workflow_engine", None))
    return TaskRefOut(task_id=out.id, kind=out.kind, status=out.status)


@router.get("/embeddings/pgvector-spec", response_model=PgvectorSpecOut)
def pgvector_spec(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> PgvectorSpecOut:
    return service.pgvector_spec(db, ctx)
