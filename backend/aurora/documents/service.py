"""documents service: submit (async), pipeline run, list/get/delete, search with citations.

Document text is untrusted DATA: it is scanned on ingest (blocked/suspicious content is rejected), flagged
`untrusted` on every search hit, and never treated as instructions or trusted memory.
"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Any

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.documents import (
    ChunkOut,
    Citation,
    DocClass,
    DocHitOut,
    DocIngestIn,
    DocSearchIn,
    DocStatus,
    DocumentOut,
)
from ..contracts.protocols import SERVICE_EMBEDDINGS
from ..contracts.tasks import TaskCreate
from ..embeddings.service import MAX_TEXT_CHARS
from ..errors import NotFound, Unavailable, ValidationFailed
from ..pagination import clamp_limit, paginate
from ..security import service as security
from ..tasks import service as tasks_service
from ..uploads import service as uploads
from . import pipeline
from .models import DocumentsChunk, DocumentsDocument

TASK_KIND = "documents.ingest"
EMBED_BATCH = 32
SEARCH_SCAN_CAP = 50_000


# ---- mapping -----------------------------------------------------------------------------------------------------
def to_out(d: DocumentsDocument) -> DocumentOut:
    return DocumentOut(
        id=d.id, title=d.title, collection=d.collection, status=DocStatus(d.status), content_type=d.content_type,
        doc_class=DocClass(d.doc_class), sha256=d.sha256, chunk_count=d.chunk_count, char_count=d.char_count,
        source=dict(d.source or {}), duplicate_of=d.duplicate_of, reject_reason=d.reject_reason,
        embedding_model=d.embedding_model, embedding_neural=d.embedding_neural, task_id=d.task_id,
        created_by=d.created_by, created_at=d.created_at, updated_at=d.updated_at)


def chunk_out(c: DocumentsChunk) -> ChunkOut:
    return ChunkOut(id=c.id, document_id=c.document_id, index=c.idx, text=c.text, char_start=c.char_start,
                    char_end=c.char_end, page=c.page)


def _parse_date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _parse_dt(v: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def citation_for(d: DocumentsDocument, c: DocumentsChunk) -> Citation:
    s = d.source or {}
    return Citation(document_id=d.id, chunk_id=c.id, title=d.title, chunk_index=c.idx, page=c.page,
                    source_url=s.get("source_url"), license=s.get("license"),
                    publication_date=_parse_date(s.get("publication_date")),
                    collected_at=_parse_dt(s.get("collected_at")), reliability=s.get("reliability"))


def _get(db: Session, ctx: AuthContext, doc_id: uuid.UUID) -> DocumentsDocument:
    d = db.execute(select(DocumentsDocument).where(DocumentsDocument.id == doc_id,
                                                    DocumentsDocument.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if d is None:
        raise NotFound("Document not found")
    return d


def get_document(db: Session, ctx: AuthContext, doc_id: uuid.UUID) -> DocumentOut:
    return to_out(_get(db, ctx, doc_id))


def list_documents(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, status: str | None,
                   collection: str | None, q: str | None) -> tuple[list[DocumentOut], str | None]:
    stmt = select(DocumentsDocument).where(DocumentsDocument.tenant_id == ctx.tenant_id)
    if status:
        if status not in {s.value for s in DocStatus}:
            raise ValidationFailed("Invalid status", details={"allowed": [s.value for s in DocStatus]})
        stmt = stmt.where(DocumentsDocument.status == status)
    if collection:
        stmt = stmt.where(DocumentsDocument.collection == collection)
    if q:
        like = "%" + q.lower().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
        stmt = stmt.where(func.lower(DocumentsDocument.title).like(like, escape="\\"))
    rows, nxt = paginate(db, stmt, DocumentsDocument, limit=limit, cursor=cursor)
    return [to_out(r) for r in rows], nxt


def list_chunks(db: Session, ctx: AuthContext, doc_id: uuid.UUID, *, limit: int | None,
                cursor: str | None) -> tuple[list[ChunkOut], str | None]:
    """Chunks in document order (idx ascending); the cursor is the opaque last index."""
    _get(db, ctx, doc_id)
    n = clamp_limit(limit)
    after = -1
    if cursor:
        try:
            after = int(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode().removeprefix("i:"))
        except ValueError as exc:
            raise ValidationFailed("Invalid pagination cursor", details={"field": "cursor"}) from exc
    rows = list(db.execute(select(DocumentsChunk).where(
        DocumentsChunk.tenant_id == ctx.tenant_id, DocumentsChunk.document_id == doc_id, DocumentsChunk.idx > after)
        .order_by(DocumentsChunk.idx).limit(n + 1)).scalars())
    nxt = None
    if len(rows) > n:
        rows = rows[:n]
        nxt = base64.urlsafe_b64encode(f"i:{rows[-1].idx}".encode()).decode().rstrip("=")
    return [chunk_out(r) for r in rows], nxt


# ---- submit ------------------------------------------------------------------------------------------------------
def _submit_task(db: Session, ctx: AuthContext, d: DocumentsDocument, engine: Any) -> None:
    doc_id = d.id
    try:
        t = tasks_service.submit(db, ctx, TaskCreate(kind=TASK_KIND, title=f"Ingest: {d.title}"[:200],
                                                     input={"document_id": str(doc_id)}), engine)
    except Exception as exc:
        db.rollback()
        d = _get(db, ctx, doc_id)
        d.status, d.reject_reason = DocStatus.failed.value, f"Could not enqueue ingest task: {type(exc).__name__}"
        db.commit()
        raise
    d = _get(db, ctx, doc_id)
    d.task_id = t.id
    db.commit()
    db.refresh(d)


def submit(db: Session, ctx: AuthContext, body: DocIngestIn, engine: Any) -> DocumentOut:
    if (body.upload_id is None) == (body.text is None):
        raise ValidationFailed("Provide exactly one of upload_id or text")
    if body.chunk_overlap >= body.chunk_chars // 2:
        raise ValidationFailed("chunk_overlap must be smaller than half of chunk_chars")
    now = utcnow()
    source = body.source.model_dump(mode="json", exclude_none=True)
    if body.source.collected_at is None:
        source["collected_at"] = now.isoformat()  # ingestion time, flagged as defaulted (never a guessed origin date)
        source["collected_at_defaulted"] = True
    text = pipeline.normalise(body.text) if body.text is not None else None
    sha, ctype = "", "text/plain"
    if body.upload_id is not None:
        up, _ = uploads.get_for_ctx(db, ctx, body.upload_id)  # NotFound for foreign/nonexistent uploads
        sha, ctype = up.sha256, up.content_type
        source["upload_filename"] = up.filename
    elif text is not None:
        sha = pipeline.content_hash(text)
    d = DocumentsDocument(
        tenant_id=ctx.tenant_id, title=body.title, collection=body.collection, status=DocStatus.queued.value,
        content_type=ctype, sha256=sha, char_count=len(text or ""), source=source, created_by=ctx.user_id,
        upload_id=body.upload_id, raw_text=text, chunk_chars=body.chunk_chars, chunk_overlap=body.chunk_overlap)
    db.add(d)
    db.flush()
    audit.record(db, ctx, "documents.ingest", resource_type="document", resource_id=d.id,
                 details={"collection": d.collection, "upload": body.upload_id is not None, "chars": d.char_count})
    db.flush()
    _submit_task(db, ctx, d, engine)
    return to_out(d)


def reingest(db: Session, ctx: AuthContext, doc_id: uuid.UUID, engine: Any) -> DocumentOut:
    d = _get(db, ctx, doc_id)
    if d.status in (DocStatus.queued.value, DocStatus.processing.value):
        raise ValidationFailed("Document is already being processed")
    _drop_chunks(db, ctx, d.id)
    d.status, d.reject_reason, d.duplicate_of = DocStatus.queued.value, None, None
    d.chunk_count, d.embedding_model, d.embedding_neural = 0, None, None
    audit.record(db, ctx, "documents.reingest", resource_type="document", resource_id=d.id)
    db.flush()
    _submit_task(db, ctx, d, engine)
    return to_out(d)


def _drop_chunks(db: Session, ctx: AuthContext, doc_id: uuid.UUID) -> None:
    db.execute(delete(DocumentsChunk).where(DocumentsChunk.tenant_id == ctx.tenant_id,
                                            DocumentsChunk.document_id == doc_id))


def delete_document(db: Session, ctx: AuthContext, doc_id: uuid.UUID) -> None:
    d = _get(db, ctx, doc_id)
    for other in db.execute(select(DocumentsDocument).where(
            DocumentsDocument.tenant_id == ctx.tenant_id, DocumentsDocument.duplicate_of == d.id)).scalars():
        other.duplicate_of = None  # the original is gone; the duplicate record stays, honestly unlinked
    _drop_chunks(db, ctx, d.id)
    audit.record(db, ctx, "documents.delete", resource_type="document", resource_id=d.id,
                 details={"title": d.title[:120], "chunks": d.chunk_count})
    db.delete(d)
    db.flush()


# ---- pipeline (runs in the task worker) ---------------------------------------------------------------------------
def _reject(db: Session, ctx: AuthContext, d: DocumentsDocument, reason: str,
            status: DocStatus = DocStatus.rejected) -> dict[str, Any]:
    d.status, d.reject_reason = status.value, reason[:500]
    audit.record(db, ctx, f"documents.ingest.{status.value}", resource_type="document", resource_id=d.id,
                 outcome="denied" if status == DocStatus.rejected else "failure", details={"reason": d.reject_reason})
    db.flush()
    return {"document_id": str(d.id), "status": d.status, "reason": d.reject_reason}


def _load_content(db: Session, ctx: AuthContext, d: DocumentsDocument) -> pipeline.Extracted:
    if d.upload_id is None:
        return pipeline.Extracted(d.raw_text or "", [])
    up, path = uploads.get_for_ctx(db, ctx, d.upload_id)
    d.content_type = up.content_type
    if up.content_type not in pipeline.SUPPORTED_TYPES:
        raise pipeline.ExtractError(f"Unsupported content type {up.content_type!r}")
    if up.scan_verdict != "clean" and up.content_type != "application/pdf":
        raise pipeline.ExtractError("Upload is quarantined by the upload scanner")
    return pipeline.extract(path.read_bytes(), up.content_type)  # quarantined PDFs are re-scanned after extraction


def _embed(db: Session, ctx: AuthContext, texts: list[str]) -> tuple[list[list[float]], dict[str, Any]]:
    svc = registry.get_service(SERVICE_EMBEDDINGS)
    if svc is None:
        raise Unavailable("Embeddings service is not loaded")
    vecs: list[list[float]] = []
    meta: dict[str, Any] = {}
    for i in range(0, len(texts), EMBED_BATCH):
        v, meta = svc.embed(db, ctx, [t[:MAX_TEXT_CHARS] for t in texts[i:i + EMBED_BATCH]])
        vecs.extend(v)
    return vecs, meta


def run_pipeline(db: Session, ctx: AuthContext, doc_id: uuid.UUID, *,
                 check: Callable[[], None] = lambda: None) -> dict[str, Any]:
    """validate -> extract -> scan -> dedup -> classify -> chunk -> embed -> store. Never raises for content problems."""
    d = _get(db, ctx, doc_id)
    d.status = DocStatus.processing.value
    d.reject_reason = None
    db.flush()
    try:
        ex = _load_content(db, ctx, d)
    except pipeline.ExtractError as exc:
        return _reject(db, ctx, d, str(exc))
    except NotFound:
        return _reject(db, ctx, d, "Source upload not found or not accessible", DocStatus.failed)
    check()
    text = ex.text
    if not text.strip():
        return _reject(db, ctx, d, "No extractable text (empty or image-only document)")
    d.char_count = len(text)
    scan = security.scan_text(db, ctx, text, "document", resource_ref=str(d.id))
    d.source = {**(d.source or {}), "scan_verdict": scan.verdict.value}
    if scan.verdict.value != "clean":
        return _reject(db, ctx, d, f"Content scan verdict {scan.verdict.value}: possible prompt injection")
    d.sha256 = pipeline.content_hash(text)
    orig = db.execute(select(DocumentsDocument).where(
        DocumentsDocument.tenant_id == ctx.tenant_id, DocumentsDocument.sha256 == d.sha256,
        DocumentsDocument.status == DocStatus.stored.value, DocumentsDocument.id != d.id)
        .order_by(DocumentsDocument.created_at)).scalars().first()
    if orig is not None:
        d.duplicate_of = orig.id
        d.status = DocStatus.duplicate.value
        d.reject_reason = "Identical content already stored"
        audit.record(db, ctx, "documents.ingest.duplicate", resource_type="document", resource_id=d.id,
                     details={"duplicate_of": str(orig.id)})
        db.flush()
        return {"document_id": str(d.id), "status": d.status, "duplicate_of": str(orig.id)}
    d.doc_class = pipeline.classify(text).value
    d.source = {**d.source, "classification_method": pipeline.CLASSIFIER}
    chunks = pipeline.chunk(text, d.chunk_chars, d.chunk_overlap, ex.page_starts)
    check()
    try:
        vecs, meta = _embed(db, ctx, [c.text for c in chunks])
    except Unavailable as exc:
        return _reject(db, ctx, d, f"Embedding unavailable: {exc.message}"[:500], DocStatus.failed)
    check()
    _drop_chunks(db, ctx, d.id)
    for c, v in zip(chunks, vecs, strict=True):
        db.add(DocumentsChunk(
            tenant_id=ctx.tenant_id, document_id=d.id, collection=d.collection, idx=c.index, text=c.text,
            text_hash=pipeline.content_hash(c.text), char_start=c.start, char_end=c.end, page=c.page,
            embedding=v, embedding_provider=meta["provider"], embedding_model=meta["model"],
            embedding_dim=meta["dim"], embedding_version=meta["version"]))
    d.chunk_count, d.status = len(chunks), DocStatus.stored.value
    d.embedding_model, d.embedding_neural = meta["model"], bool(meta["neural"])
    audit.record(db, ctx, "documents.ingest.stored", resource_type="document", resource_id=d.id,
                 details={"chunks": len(chunks), "doc_class": d.doc_class, "embedding_model": meta["model"]})
    db.flush()
    return {"document_id": str(d.id), "status": d.status, "chunks": len(chunks), "doc_class": d.doc_class,
            "embedding_model": meta["model"], "embedding_neural": bool(meta["neural"]), "simulated": False}


# ---- embedding source (plugin `embedding_source`, owner `documents`) -------------------------------------------------
def embedding_source(db: Session, ctx: AuthContext) -> Iterator[tuple[str, str]]:
    """(chunk_id, text) of every chunk of the caller's tenant's stored documents, for `embeddings.reembed`."""
    last: uuid.UUID | None = None
    while True:
        stmt = (select(DocumentsChunk.id, DocumentsChunk.text)
                .join(DocumentsDocument, DocumentsDocument.id == DocumentsChunk.document_id)
                .where(DocumentsChunk.tenant_id == ctx.tenant_id, DocumentsDocument.tenant_id == ctx.tenant_id,
                       DocumentsDocument.status == DocStatus.stored.value)
                .order_by(DocumentsChunk.id).limit(200))
        if last is not None:
            stmt = stmt.where(DocumentsChunk.id > last)
        rows = db.execute(stmt).all()
        if not rows:
            return
        for cid, text in rows:
            yield str(cid), text
        last = rows[-1][0]


def embedding_sink(db: Session, ctx: AuthContext, vectors: dict[str, list[float]], meta: dict[str, Any]) -> None:
    """Plugin `embedding_sink` (owner `documents`): write re-embedded vectors back to the chunks that search reads."""
    ids: list[uuid.UUID] = []
    for k in vectors:
        try:
            ids.append(uuid.UUID(k))
        except ValueError:
            continue
    if not ids:
        return
    for c in db.execute(select(DocumentsChunk).where(DocumentsChunk.tenant_id == ctx.tenant_id,
                                                      DocumentsChunk.id.in_(ids))).scalars():
        c.embedding = list(vectors[str(c.id)])
        c.embedding_provider, c.embedding_model = meta["provider"], meta["model"]
        c.embedding_dim, c.embedding_version = meta["dim"], meta["version"]
    db.flush()


# ---- search ------------------------------------------------------------------------------------------------------
def search(db: Session, ctx: AuthContext, body: DocSearchIn) -> list[DocHitOut]:
    svc = registry.get_service(SERVICE_EMBEDDINGS)
    if svc is None:
        raise Unavailable("Embeddings service is not loaded")
    qv, meta = svc.embed(db, ctx, [body.query[:MAX_TEXT_CHARS]])
    stmt = (select(DocumentsChunk.id, DocumentsChunk.embedding)
            .join(DocumentsDocument, DocumentsDocument.id == DocumentsChunk.document_id)
            .where(DocumentsChunk.tenant_id == ctx.tenant_id, DocumentsDocument.tenant_id == ctx.tenant_id,
                   DocumentsDocument.status == DocStatus.stored.value,
                   DocumentsChunk.embedding_model == meta["model"], DocumentsChunk.embedding_dim == meta["dim"],
                   DocumentsChunk.embedding_version == meta["version"]).limit(SEARCH_SCAN_CAP))
    if body.collection:
        stmt = stmt.where(DocumentsChunk.collection == body.collection)
    rows = db.execute(stmt).all()
    if not rows:
        return []
    ids = [r[0] for r in rows]
    mat = np.asarray([r[1] for r in rows], dtype=np.float64)
    q = np.asarray(qv[0], dtype=np.float64)
    nq = float(np.linalg.norm(q))
    norms = np.linalg.norm(mat, axis=1)
    safe = np.where(norms > 0, norms, 1.0)
    sims = (mat @ q) / safe / (nq or 1.0) if nq > 0 else np.zeros(len(ids))
    pool = [int(i) for i in np.argsort(-sims)[: max(body.k * 4, 20)] if sims[i] > 0]
    if not pool:
        return []
    chunks = {c.id: c for c in db.execute(select(DocumentsChunk).where(
        DocumentsChunk.tenant_id == ctx.tenant_id, DocumentsChunk.id.in_([ids[i] for i in pool]))).scalars()}
    scored = [(ids[i], float(sims[i])) for i in pool]
    if body.rerank:  # lexical reranker unless a neural one is registered; blended with the cosine score
        rr = svc.rerank(body.query, [chunks[cid].text for cid, _ in scored])
        top = max(rr) if rr and max(rr) > 0 else 1.0
        scored = [(cid, 0.5 * s + 0.5 * max(0.0, r) / top) for (cid, s), r in zip(scored, rr, strict=True)]
    scored.sort(key=lambda t: -t[1])
    docs = {d.id: d for d in db.execute(select(DocumentsDocument).where(
        DocumentsDocument.tenant_id == ctx.tenant_id,
        DocumentsDocument.id.in_({chunks[cid].document_id for cid, _ in scored}))).scalars()}
    return [DocHitOut(chunk=chunk_out(chunks[cid]), score=round(s, 6),
                      citation=citation_for(docs[chunks[cid].document_id], chunks[cid]), untrusted=True,
                      embedding_model=meta["model"]) for cid, s in scored[: body.k]]


# ---- overview ----------------------------------------------------------------------------------------------------
def overview_section(db: Session, ctx: AuthContext) -> dict[str, Any]:
    t = ctx.tenant_id
    docs = db.execute(select(func.count()).select_from(DocumentsDocument).where(
        DocumentsDocument.tenant_id == t)).scalar() or 0
    rejected = db.execute(select(func.count()).select_from(DocumentsDocument).where(
        DocumentsDocument.tenant_id == t, DocumentsDocument.status == DocStatus.rejected.value)).scalar() or 0
    chunks = db.execute(select(func.count()).select_from(DocumentsChunk).where(
        DocumentsChunk.tenant_id == t)).scalar() or 0
    model = db.execute(select(DocumentsDocument.embedding_model).where(
        DocumentsDocument.tenant_id == t, DocumentsDocument.embedding_model.is_not(None))
        .order_by(DocumentsDocument.updated_at.desc()).limit(1)).scalar()
    return {"documents": docs, "chunks": chunks, "rejected": rejected, "embedding_model": model}
