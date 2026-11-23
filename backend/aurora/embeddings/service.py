"""Embeddings service: provider resolution, embed/rerank, vector bookkeeping, stats, pgvector spec, re-embed."""

from __future__ import annotations

import hashlib
import importlib
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import registry
from ..config import Settings
from ..contracts.common import AuthContext, Availability
from ..contracts.embeddings import (
    EmbeddingProviderOut,
    EmbedOut,
    PgvectorSpecOut,
    RerankItem,
    RerankOut,
    VectorStatRow,
    VectorStatsOut,
)
from ..contracts.protocols import PLUGIN_EMBEDDING_PROVIDER, PLUGIN_RERANKER
from ..errors import BadRequest, Unavailable, UpstreamError, ValidationFailed
from . import providers
from .models import EmbeddingsVector

log = logging.getLogger("aurora.embeddings")

OWNER_MODULES = ("memory", "documents", "knowledge_graph")
MAX_TEXT_CHARS = 20_000
PLUGIN_EMBEDDING_SINK = "embedding_sink"  # optional: callable(db, ctx, {owner_id: vector}, meta) keeping the owner's own copy in sync
PLUGIN_EMBEDDING_SOURCE = "embedding_source"  # optional: callable(db, ctx) -> Iterator[(owner_id, text)] per owner module
_settings: Settings | None = None


def configure(settings: Settings) -> None:
    global _settings
    _settings = settings


def _norm(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def _lazy(module: str) -> Any | None:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if exc.name == module:
            return None
        raise


def _audit(db: Session, ctx: AuthContext, action: str, resource_id: str | None = None, *, outcome: str = "success",
           details: dict[str, Any] | None = None) -> None:
    mod = _lazy("aurora.audit.service")
    if mod is None:
        log.warning("audit module unavailable; %s not recorded", action)
        return
    mod.record(db, ctx, action, resource_type="embeddings", resource_id=resource_id, outcome=outcome,
               details=details or {})


def _gate(db: Session, ctx: AuthContext, action: str, resource: str) -> None:
    mod = _lazy("aurora.security.service")
    if mod is None:
        return
    mod.assert_not_stopped(db, ctx)
    mod.require_allowed(db, ctx, action, resource=resource)


# ---- provider resolution ---------------------------------------------------------------------------------------
def _local_providers() -> dict[str, Any]:
    out: dict[str, Any] = {providers.LOCAL_HASH_NAME: providers.LocalHashProvider(),
                           providers.ST_NAME: providers.SentenceTransformersProvider()}
    for name, impl in registry.list_plugins(PLUGIN_EMBEDDING_PROVIDER).items():
        out[_norm(name)] = impl
    return out


def _gateway_providers(db: Session, ctx: AuthContext) -> dict[str, providers.GatewayEmbeddingProvider]:
    gp = _lazy("aurora.gateway_providers.service")
    if gp is None:
        return {}
    out: dict[str, providers.GatewayEmbeddingProvider] = {}
    known = {(p, d) for p, d in db.execute(
        select(EmbeddingsVector.provider, func.max(EmbeddingsVector.dim))
        .where(EmbeddingsVector.tenant_id == ctx.tenant_id).group_by(EmbeddingsVector.provider))}
    dims = dict(known)
    for row in gp.list_enabled(db, ctx.tenant_id):
        if row.kind.value != "openai_compatible":
            continue  # anthropic has no embeddings API; local_fallback is a chat stub
        try:
            adapter = gp.get_adapter(db, row.id, tenant_id=ctx.tenant_id)
        except Exception as exc:  # noqa: BLE001 - e.g. missing base_url: skip, honest absence
            log.info("gateway provider %s skipped for embeddings: %s", row.name, type(exc).__name__)
            continue
        name = f"gateway:{row.name}"
        out[_norm(name)] = providers.GatewayEmbeddingProvider(
            row.name, adapter.base_url, getattr(adapter, "_key", None), row.default_model,
            status=row.status.value, known_dim=dims.get(name), has_vectors=name in dims)
    return out


def all_providers(db: Session, ctx: AuthContext) -> dict[str, Any]:
    return {**_local_providers(), **_gateway_providers(db, ctx)}


def default_provider_name() -> str:
    want = _norm(_settings.embedding_default_provider) if _settings else "local-hash"
    return providers.LOCAL_HASH_NAME if want in ("local-hash", "") else want


def resolve(db: Session, ctx: AuthContext, name: str | None) -> Any:
    wanted = _norm(name) if name else default_provider_name()
    prov = all_providers(db, ctx).get(wanted)
    if prov is None:
        raise BadRequest(f"Unknown embedding provider {name or wanted!r}")
    if prov.availability() in (Availability.unavailable, Availability.not_configured):
        raise Unavailable(f"Embedding provider {prov.name!r} is {prov.availability().value}",
                          details={"provider": prov.name, "availability": prov.availability().value})
    return prov


def to_out(p: Any) -> EmbeddingProviderOut:
    detail = p.detail() if hasattr(p, "detail") else ""
    return EmbeddingProviderOut(name=p.name, kind=p.kind, model=p.model, dim=p.dim, version=p.version,
                                availability=p.availability(), neural=bool(p.neural), detail=detail)


def list_providers(db: Session, ctx: AuthContext) -> list[EmbeddingProviderOut]:
    return [to_out(p) for _, p in sorted(all_providers(db, ctx).items())]


# ---- embed -----------------------------------------------------------------------------------------------------
def _check_texts(texts: Sequence[str]) -> None:
    if not texts:
        raise ValidationFailed("texts must not be empty")
    for t in texts:
        if not isinstance(t, str) or not t.strip():
            raise ValidationFailed("texts must be non-empty strings")
        if len(t) > MAX_TEXT_CHARS:
            raise ValidationFailed(f"text exceeds {MAX_TEXT_CHARS} characters")


def embed(db: Session, ctx: AuthContext, texts: Sequence[str], *,
          provider: str | None = None) -> tuple[list[list[float]], dict[str, Any]]:
    """Returns (vectors, {provider, model, dim, version, neural}). Raises Unavailable; never returns made-up vectors."""
    _check_texts(texts)
    prov = resolve(db, ctx, provider)
    if prov.neural and prov.kind == "openai_compatible":  # text leaves the process: security gate
        _gate(db, ctx, "embeddings.embed", f"provider:{prov.name}")
    vecs = prov.embed(list(texts))
    if len(vecs) != len(texts):
        raise Unavailable("Provider returned the wrong number of vectors")
    dim = len(vecs[0])
    return vecs, {"provider": prov.name, "model": prov.model, "dim": dim, "version": prov.version,
                  "neural": bool(prov.neural)}


def embed_out(db: Session, ctx: AuthContext, texts: Sequence[str], provider: str | None,
              include_vectors: bool) -> EmbedOut:
    vecs, meta = embed(db, ctx, texts, provider=provider)
    return EmbedOut(**meta, count=len(vecs), vectors=vecs if include_vectors else None)


# ---- rerank ----------------------------------------------------------------------------------------------------
def _reranker(name: str | None) -> Any:
    rr = registry.list_plugins(PLUGIN_RERANKER)
    rr.setdefault(providers.LEXICAL_RERANKER, providers.LexicalCrossReranker())
    want = name or providers.LEXICAL_RERANKER
    impl = rr.get(want)
    if impl is None:
        raise BadRequest(f"Unknown reranker {want!r}", details={"available": sorted(rr)})
    return impl


def rerank(query: str, candidates: Sequence[str], *, reranker: str | None = None) -> list[float]:
    return list(_reranker(reranker).rerank(query, candidates))


def rerank_out(query: str, candidates: Sequence[str], reranker: str | None, top_k: int | None) -> RerankOut:
    impl = _reranker(reranker)
    scores = list(impl.rerank(query, candidates))
    if len(scores) != len(candidates):
        raise Unavailable("Reranker returned the wrong number of scores")
    order = sorted(range(len(candidates)), key=lambda i: (-scores[i], i))[: top_k or len(candidates)]
    return RerankOut(reranker=impl.name, neural=bool(impl.neural),
                     items=[RerankItem(index=i, score=float(scores[i]), text=candidates[i]) for i in order])


class EmbeddingServiceImpl:
    """Registered as service `embeddings` (contracts.protocols.EmbeddingService)."""

    def embed(self, db: Session, ctx: AuthContext, texts: Sequence[str], *,
              provider: str | None = None) -> tuple[list[list[float]], dict[str, Any]]:
        return embed(db, ctx, texts, provider=provider)

    def rerank(self, query: str, candidates: Sequence[str], *, reranker: str | None = None) -> list[float]:
        return rerank(query, candidates, reranker=reranker)

    def default_provider_name(self) -> str:
        return default_provider_name()


# ---- vector bookkeeping ----------------------------------------------------------------------------------------
def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def store_vectors(db: Session, ctx: AuthContext, owner_module: str, items: Sequence[tuple[str, str]], *,
                  provider: str | None = None) -> dict[str, Any]:
    """Embed (owner_id, text) pairs and upsert them with (provider, model, dim, version). Returns the meta."""
    if owner_module not in OWNER_MODULES:
        raise ValidationFailed("owner_module invalid", details={"allowed": list(OWNER_MODULES)})
    if not items:
        raise ValidationFailed("items must not be empty")
    vecs, meta = embed(db, ctx, [t for _, t in items], provider=provider)
    existing = {r.owner_id: r for r in db.execute(select(EmbeddingsVector).where(
        EmbeddingsVector.tenant_id == ctx.tenant_id, EmbeddingsVector.owner_module == owner_module,
        EmbeddingsVector.owner_id.in_([i for i, _ in items]))).scalars()}
    for (oid, text), vec in zip(items, vecs, strict=True):
        row = existing.get(oid)
        if row is None:
            row = EmbeddingsVector(tenant_id=ctx.tenant_id, owner_module=owner_module, owner_id=oid)
            db.add(row)
        row.text_hash, row.provider, row.model = text_hash(text), meta["provider"], meta["model"]
        row.dim, row.version, row.neural, row.vector = meta["dim"], meta["version"], meta["neural"], vec
    db.flush()
    sink = registry.get_plugin(PLUGIN_EMBEDDING_SINK, owner_module)
    if sink is not None:  # owner keeps its own searchable copy (documents_chunk.embedding): re-embedding must update it too
        sink(db, ctx, {oid: vec for (oid, _), vec in zip(items, vecs, strict=True)}, meta)
    return meta


def delete_vectors(db: Session, ctx: AuthContext, owner_module: str, owner_ids: Sequence[str]) -> int:
    """Remove derived vectors for deleted owner rows (tenant-scoped). Returns the number of rows removed."""
    ids = [str(i) for i in owner_ids]
    if not ids:
        return 0
    res = db.execute(delete(EmbeddingsVector).where(
        EmbeddingsVector.tenant_id == ctx.tenant_id, EmbeddingsVector.owner_module == owner_module,
        EmbeddingsVector.owner_id.in_(ids)))
    return int(res.rowcount or 0)  # type: ignore[attr-defined]


def _current(db: Session, ctx: AuthContext) -> tuple[str, str, int | None]:
    try:
        p = resolve(db, ctx, None)
        return p.model, p.version, p.dim
    except Exception:  # noqa: BLE001 - default unavailable: stale is undefined, report relative to local hash
        lh = providers.LocalHashProvider()
        return lh.model, lh.version, lh.dim


def stats(db: Session, ctx: AuthContext) -> VectorStatsOut:
    model, version, _ = _current(db, ctx)
    t = EmbeddingsVector
    rows = db.execute(select(t.owner_module, t.provider, t.model, t.dim, t.version, func.count())
                      .where(t.tenant_id == ctx.tenant_id)
                      .group_by(t.owner_module, t.provider, t.model, t.dim, t.version)
                      .order_by(t.owner_module, t.provider, t.model, t.version)).all()
    out = [VectorStatRow(owner_module=a, provider=b, model=c, dim=d, version=e, count=n) for a, b, c, d, e, n in rows]
    stale = sum(r.count for r in out if (r.model, r.version) != (model, version))
    return VectorStatsOut(rows=out, total=sum(r.count for r in out), stale=stale)


def pgvector_spec(db: Session, ctx: AuthContext) -> PgvectorSpecOut:
    _, _, dim = _current(db, ctx)
    if dim is None:
        dim = db.execute(select(func.max(EmbeddingsVector.dim)).where(
            EmbeddingsVector.tenant_id == ctx.tenant_id)).scalar() or providers.LocalHashProvider.DIM
    return PgvectorSpecOut(
        column_type=f"vector({dim})",
        index_ddl=("CREATE EXTENSION IF NOT EXISTS vector;\n"
                   f"ALTER TABLE embeddings_vector ADD COLUMN vector_pg vector({dim});\n"
                   "CREATE INDEX ix_embeddings_vector_hnsw ON embeddings_vector "
                   "USING hnsw (vector_pg vector_cosine_ops) WHERE dim = " + str(dim) + ";"),
        applied=False,
        note=("Specification only: never executed here (tests run on SQLite). A pgvector column has a fixed "
              "dimension, so rows of a different dim stay in the JSON column until re-embedded; migrate with "
              "UPDATE ... SET vector_pg = vector::text::vector after the column exists."))


# ---- re-embed --------------------------------------------------------------------------------------------------
def _memory_source(db: Session, ctx: AuthContext) -> Iterator[tuple[str, str]]:
    mem = _lazy("aurora.memory.service")
    if mem is None:
        raise Unavailable("memory module is not loaded")
    cursor: str | None = None
    while True:
        items, cursor = mem.list_records(db, ctx, limit=200, cursor=cursor, status="active")
        for r in items:
            yield str(r.id), r.content
        if not cursor:
            return


def get_source(owner_module: str) -> Callable[[Session, AuthContext], Iterator[tuple[str, str]]]:
    if owner_module == "memory":
        return _memory_source
    src = registry.get_plugin(PLUGIN_EMBEDDING_SOURCE, owner_module)
    if src is None:
        raise Unavailable(f"No embedding source registered for {owner_module!r}; the owning module must register a "
                          f"'{PLUGIN_EMBEDDING_SOURCE}' plugin")
    return src  # type: ignore[no-any-return]


MAX_BATCH = 256
RETRIES = 3
BACKOFF_S = 0.5
_sleep = time.sleep


def run_reembed(db: Session, ctx: AuthContext, params: dict[str, Any], *, check: Callable[[], None],
                progress: Callable[[float, str], None] | None = None,
                commit: Callable[[], None] | None = None) -> dict[str, Any]:
    """Re-embed in batches. With `commit`, each batch is committed (releasing write locks) BEFORE `progress`
    runs, so partial progress survives a mid-run failure and `only_stale` can resume."""
    owner = str(params.get("owner_module", "memory"))
    if owner not in ("memory", "documents"):
        raise ValidationFailed("owner_module must be memory or documents")
    target = resolve(db, ctx, str(params["target_provider"]))
    only_stale = bool(params.get("only_stale", True))
    batch_size = max(1, min(int(params.get("batch_size", 32)), MAX_BATCH))
    source = get_source(owner)
    current = {r.owner_id: (r.provider, r.model, r.version, r.text_hash) for r in db.execute(
        select(EmbeddingsVector).where(EmbeddingsVector.tenant_id == ctx.tenant_id,
                                       EmbeddingsVector.owner_module == owner)).scalars()}
    total = processed = skipped = 0
    meta: dict[str, Any] = {}
    batch: list[tuple[str, str]] = []

    def flush() -> None:
        nonlocal processed, meta
        if batch:
            for attempt in range(RETRIES):
                try:
                    meta = store_vectors(db, ctx, owner, batch, provider=target.name)
                    break
                except (Unavailable, UpstreamError):
                    if attempt == RETRIES - 1:
                        raise
                    db.rollback()
                    _sleep(BACKOFF_S * 2 ** attempt)
            if commit:
                commit()
            processed += len(batch)
            batch.clear()
            if progress:
                progress(0.0, f"re-embedded {processed}")

    for oid, text in source(db, ctx):
        check()
        total += 1
        row = current.get(oid)
        if only_stale and row is not None and row[:3] == (
                target.name, target.model, target.version) and row[3] == text_hash(text):
            skipped += 1
            continue
        batch.append((oid, text))
        if len(batch) >= batch_size:
            flush()
    flush()
    _audit(db, ctx, "embeddings.reembed.complete", owner,
           details={"target_provider": target.name, "processed": processed, "skipped": skipped, "total": total})
    return {"owner_module": owner, "target_provider": target.name, "model": target.model, "version": target.version,
            "dim": meta.get("dim", target.dim), "neural": bool(target.neural), "total": total,
            "processed": processed, "skipped": skipped, "simulated": False}


def start_reembed(db: Session, ctx: AuthContext, body: Any, engine: Any) -> Any:
    from ..contracts.tasks import TaskCreate

    tasks = _lazy("aurora.tasks.service")
    if tasks is None:
        raise Unavailable("tasks module is not loaded")
    resolve(db, ctx, body.target_provider)  # fail fast (unknown/unavailable provider) before queueing
    out = tasks.submit(db, ctx, TaskCreate(kind="embeddings.reembed", title=f"Re-embed {body.owner_module}",
                                           input=body.model_dump(mode="json")), engine)
    _audit(db, ctx, "embeddings.reembed.start", str(out.id),
           details={"target_provider": body.target_provider, "owner_module": body.owner_module})
    return out

