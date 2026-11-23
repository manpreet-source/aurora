"""Built-in task kinds (Phase 1): system.noop, llm.complete, document.ingest, benchmark.smoke.

Brief names -> kinds: chat-completion = `llm.complete`, document-ingest = `document.ingest`,
benchmark-smoke = `benchmark.smoke`. No agent/multi-step reasoning kind exists (planned, not built).
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..contracts.common import Maturity, RiskLevel
from ..contracts.gateway import ChatMessage
from ..contracts.intelligence import ExecutionContext
from ..contracts.tasks import TaskContext
from ..errors import NotFound, Unavailable
from . import gates
from .kinds import TaskKind, register_task_kind
from .runtime import TaskEmitter


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _schema(m: type[BaseModel]) -> dict[str, Any]:
    return m.model_json_schema()


# ------------------------------------------------------------------ system.noop
class NoopIn(_In):
    steps: int = Field(default=3, ge=1, le=100)
    step_seconds: float = Field(default=0.2, ge=0, le=30)
    fail_at_step: int | None = Field(default=None, ge=1, description="Fail deliberately at this step (testing).")


def noop(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitter) -> dict[str, Any]:
    p = NoopIn.model_validate(inp)
    start = int((task.checkpoint or {}).get("completed", 0))
    for i in range(start, p.steps):
        emit.step(i, f"step {i + 1}/{p.steps}", "running")
        if ctx.cancel.wait(p.step_seconds):
            ctx.check()
        ctx.check()
        if p.fail_at_step == i + 1 and task.attempt == 1:
            emit.step(i, f"step {i + 1}/{p.steps}", "failed", "deliberate failure")
            raise RuntimeError(f"deliberate failure at step {i + 1}")
        emit.step(i, f"step {i + 1}/{p.steps}", "succeeded")
        emit.checkpoint({"completed": i + 1})
        emit.progress((i + 1) / p.steps)
    return {"steps_completed": p.steps, "resumed_from": start, "simulated": False}


# ------------------------------------------------------------------ llm.complete (chat-completion)
class LlmIn(_In):
    prompt: str = Field(min_length=1, max_length=20_000)
    system: str | None = Field(default=None, max_length=4_000)
    model_id: uuid.UUID | None = Field(default=None, description="Registry model id; omitted = routing policy.")
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=8192)
    conversation_id: uuid.UUID | None = None


def _gateway() -> Any:
    svc = gates._load("gateway_routing")
    if svc is None:
        raise Unavailable("Model gateway (gateway_routing) is not loaded; cannot run model tasks")
    if hasattr(svc, "stream") and hasattr(svc, "complete"):
        return svc
    from ..gateway_routing import invoke  # complete/stream currently live in gateway_routing.invoke

    return invoke


def _model_info(decision: Any, result: Any) -> dict[str, Any]:
    return {"model": getattr(decision, "model_name", getattr(result, "model", None)),
            "provider_kind": str(getattr(decision, "provider_kind", getattr(result, "provider_kind", ""))),
            "simulated": bool(getattr(result, "simulated", False)),
            "label": getattr(result, "label", None), "reason": getattr(decision, "reason", None)}


def _max_tokens(ctx: ExecutionContext, wanted: int | None, prompt: str = "") -> int | None:
    """Completion cap that fits the task budget: the gateway pre-check reserves prompt + max_tokens, so the cap
    is reduced by the estimated prompt size (a budget the prompt alone exceeds still fails, honestly)."""
    cap = ctx.budget.max_tokens
    if cap is None:
        return wanted
    from ..gateway_routing.invoke import estimate_tokens
    room = max(1, cap - estimate_tokens(prompt))
    return min(wanted, room) if wanted else room


def llm_complete(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any],
                 emit: TaskEmitter) -> dict[str, Any]:
    p = LlmIn.model_validate(inp)
    gw = _gateway()
    msgs = ([ChatMessage(role="system", content=p.system)] if p.system else []) + [
        ChatMessage(role="user", content=p.prompt)]
    emit.step(0, "scan input", "running")
    with emit.session() as db:
        gates.guard_text(db, ctx.auth, p.prompt, "task_input")
    emit.step(0, "scan input", "succeeded")
    emit.step(1, "generate", "running")
    parts: list[str] = []
    with emit.session() as db:  # routing + budget/STOP gates; committed before streaming so no txn spans the call
        stream = gw.stream(db, ctx.auth, msgs, model_id=p.model_id, task_type="chat", task_id=ctx.task_id,
                           conversation_id=p.conversation_id, temperature=p.temperature,
                           max_tokens=_max_tokens(ctx, p.max_tokens, (p.system or "") + " " + p.prompt))
    try:
        for chunk in stream:
            ctx.check()  # cancel / STOP / deadline: leaving the loop closes the stream (aborts upstream)
            if chunk.delta:
                parts.append(chunk.delta)
    finally:
        stream.close()
    res = stream.result
    emit.step(1, "generate", "succeeded")
    info = _model_info(stream.decision, res)
    emit.meta(model=info)
    out: dict[str, Any] = {"text": res.text if res and res.text else "".join(parts),
                           "finish_reason": res.finish_reason if res else None,
                           "usage": res.usage.model_dump() if res else None, "model": info,
                           "simulated": info["simulated"]}
    return out


# ------------------------------------------------------------------ document.ingest
class IngestIn(_In):
    upload_id: uuid.UUID
    chunk_chars: int = Field(default=1500, ge=200, le=4000)
    max_chunks: int = Field(default=50, ge=1, le=200)
    tags: list[str] = Field(default_factory=list, max_length=19)
    shared: bool = False


def chunk_text(text: str, size: int) -> list[str]:
    """Paragraph-aware fixed-size chunking; never returns empty chunks."""
    chunks: list[str] = []
    cur = ""
    for para in text.replace("\r\n", "\n").split("\n\n"):
        para = para.strip()
        while len(para) > size:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(para[:size])
            para = para[size:].lstrip()
        if not para:
            continue
        if cur and len(cur) + len(para) + 2 > size:
            chunks.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        chunks.append(cur)
    return chunks


def document_ingest(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any],
                    emit: TaskEmitter) -> dict[str, Any]:
    from ..contracts.memory import MemoryCreate, RecordKind, SourceRef

    p = IngestIn.model_validate(inp)
    uploads, memory = gates._load("uploads"), gates._load("memory")
    if uploads is None or memory is None:
        raise Unavailable("document.ingest needs the uploads and memory modules, which are not loaded")
    emit.step(0, "read upload", "running")
    with emit.session() as db:
        try:
            text = uploads.read_text(db, ctx.auth, p.upload_id, p.chunk_chars * p.max_chunks)
        except NotFound:
            raise
    emit.step(0, "read upload", "succeeded", f"{len(text)} chars")
    emit.step(1, "scan content", "running")
    with emit.session() as db:
        svc = gates._load("security")
        verdict = "unscanned"
        if svc is not None:
            verdict = str(svc.scan_text(db, ctx.auth, text, "document_ingest").verdict)
    emit.step(1, "scan content", "succeeded", f"verdict={verdict}")  # memory's poisoning guard re-scans each chunk
    chunks = chunk_text(text, p.chunk_chars)[:p.max_chunks]
    done = int((task.checkpoint or {}).get("chunks_done", 0))
    ids: list[str] = list((task.checkpoint or {}).get("record_ids", []))
    quarantined = int((task.checkpoint or {}).get("quarantined", 0))
    emit.step(2, "store as unverified memory", "running", f"{len(chunks)} chunks")
    for i in range(done, len(chunks)):
        ctx.check()
        with emit.session() as db:
            rec = memory.create_record(db, ctx.auth, MemoryCreate(
                content=chunks[i], kind=RecordKind.document_chunk,
                source=SourceRef(type="upload", ref=str(p.upload_id), note=f"chunk {i + 1}/{len(chunks)}"),
                tags=["ingested", *p.tags], shared=p.shared,
                metadata={"task_id": str(ctx.task_id), "chunk": i}))
        ids.append(str(rec.id))
        if str(getattr(rec, "status", "")) == "quarantined":
            quarantined += 1
        emit.checkpoint({"chunks_done": i + 1, "record_ids": ids, "quarantined": quarantined})
        emit.progress((i + 1) / max(1, len(chunks)), f"chunk {i + 1}/{len(chunks)}")
    emit.step(2, "store as unverified memory", "succeeded")
    return {"upload_id": str(p.upload_id), "chunks": len(chunks), "records_created": len(ids),
            "quarantined": quarantined, "scan_verdict": verdict, "record_ids": ids,
            "note": "Stored as unverified, untrusted data. Saving memory does not change model weights."}


# ------------------------------------------------------------------ benchmark.smoke
SMOKE_CASES: tuple[tuple[str, str, str], ...] = (
    ("arithmetic", "What is 17 + 25? Answer with only the number.", "42"),
    ("echo", "Reply with exactly one word: pong", "pong"),
    ("capital", "What is the capital of France? Answer with one word.", "paris"),
    ("reverse", "Reverse the string 'abc'. Answer with only the reversed string.", "cba"),
)


class SmokeIn(_In):
    model_id: uuid.UUID | None = None
    cases: int = Field(default=len(SMOKE_CASES), ge=1, le=len(SMOKE_CASES))


def benchmark_smoke(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any],
                    emit: TaskEmitter) -> dict[str, Any]:
    """Tiny liveness/quality smoke test through the real gateway. NOT a benchmark: n<=4, substring checks.
    If a simulated (non-LLM) model answers, the result says so and the score is not a quality signal."""
    p = SmokeIn.model_validate(inp)
    gw = _gateway()
    cases = SMOKE_CASES[:p.cases]
    details: list[dict[str, Any]] = (task.checkpoint or {}).get("details", [])[:]
    info: dict[str, Any] | None = None
    for i in range(len(details), len(cases)):
        name, prompt, expect = cases[i]
        emit.step(i, name, "running")
        t0 = time.monotonic()
        with emit.session() as db:
            res, decision = gw.complete(db, ctx.auth, [ChatMessage(role="user", content=prompt)],
                                        model_id=p.model_id, task_type="benchmark", task_id=ctx.task_id,
                                        temperature=0.0, max_tokens=_max_tokens(ctx, 64, prompt))
        latency = time.monotonic() - t0
        ok = expect in res.text.lower()
        info = _model_info(decision, res)
        details.append({"case": name, "passed": ok, "latency_seconds": round(latency, 3),
                        "tokens": res.usage.total_tokens, "simulated": bool(res.simulated),
                        "answer_excerpt": res.text[:120]})
        emit.step(i, name, "succeeded" if ok else "failed", f"{'pass' if ok else 'fail'} in {latency:.2f}s")
        emit.checkpoint({"details": details})
        emit.progress((i + 1) / len(cases))
        ctx.check()
    passed = sum(1 for d in details if d["passed"])
    simulated = any(d["simulated"] for d in details)
    score = passed / len(cases)
    info = info or {"model": None, "simulated": simulated}
    emit.meta(model=info, score=score)
    return {"score": score, "passed": passed, "total": len(cases), "cases": details, "model": info,
            "simulated": simulated,
            "caveat": (f"Smoke test only (substring checks, n={len(cases)}); not a quality benchmark."
                       + (" A simulated, non-LLM fallback answered: the score says nothing about model quality."
                          if simulated else ""))}


def register_builtin_kinds() -> None:
    register_task_kind(TaskKind("system.noop", noop, "N timed steps with checkpoints; for tests and UI demos.",
                                _schema(NoopIn), RiskLevel.low, Maturity.implemented, NoopIn))
    register_task_kind(TaskKind("llm.complete", llm_complete,
                                "Single model completion through the gateway (routing, budget, STOP enforced).",
                                _schema(LlmIn), RiskLevel.low, Maturity.implemented, LlmIn))
    register_task_kind(TaskKind("document.ingest", document_ingest,
                                "Chunk an uploaded document into unverified, scanned memory records.",
                                _schema(IngestIn), RiskLevel.medium, Maturity.implemented, IngestIn))
    register_task_kind(TaskKind("benchmark.smoke", benchmark_smoke,
                                "Tiny model smoke test (<=4 prompts, substring checks). Not a benchmark.",
                                _schema(SmokeIn), RiskLevel.low, Maturity.partial, SmokeIn))
