"""Benchmark execution. Every score comes from an item that was actually executed and checked.

An item whose model/sandbox could not be reached is recorded as `error` (neither pass nor fail)."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from .. import registry
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.eval_bench import CheckerKind
from ..contracts.gateway import ChatMessage
from ..contracts.intelligence import Cancelled, ExecutionContext
from ..contracts.protocols import ItemCheck
from ..contracts.sandbox import SandboxRequest, SandboxRunStatus
from ..errors import AppError, BudgetExceeded, SystemStopped
from ..gateway_routing import invoke
from . import suites
from .checkers import check_item, extract_code
from .models import EvalBenchItem, EvalBenchRun
from .scoring import overall, suite_scores

log = logging.getLogger("aurora.eval_bench")
_PROPAGATE = (SystemStopped, BudgetExceeded)
SYSTEM_PROMPT = ("You are being benchmarked. Answer exactly as the task asks, concisely. For questions with a short "
                 "answer, finish with a final line of the form 'Answer: <answer>'.")
CODE_PROMPT = "You are being benchmarked on coding. Reply with a single fenced Python code block and nothing else."


@dataclass
class ModelOutput:
    text: str | None
    simulated: bool = False
    label: str | None = None
    tokens: int | None = None
    error: str | None = None


def ask_model(emit: Any, auth: AuthContext, run: dict[str, Any], item: dict[str, Any]) -> ModelOutput:
    coding = item["checker"].get("kind") == CheckerKind.unit_tests.value
    if run["agent_key"]:
        runtime = registry.get_service("agent_runtime")
        if runtime is None:
            return ModelOutput(None, error="agent runtime is not available (agent_roster not loaded)")
        try:
            with emit.session() as db:
                out = runtime.invoke(db, auth, run["agent_key"], item["prompt"], model_id=run["model_id"])
        except _PROPAGATE:
            raise
        except AppError as exc:
            return ModelOutput(None, error=f"agent invoke failed: {exc.code}: {exc.message}"[:300])
        if out.status != "succeeded":
            return ModelOutput(None, simulated=out.simulated, label=out.provider_label,
                               error=f"agent run {out.status}: {out.error or ''}"[:300])
        o = out.output or {}
        text = o.get("answer") or o.get("summary") or o.get("text")
        if not isinstance(text, str):
            return ModelOutput(None, simulated=out.simulated, label=out.provider_label,
                               error="agent output has no textual answer")
        return ModelOutput(text, out.simulated, out.provider_label)
    msgs = [ChatMessage(role="system", content=CODE_PROMPT if coding else SYSTEM_PROMPT),
            ChatMessage(role="user", content=item["prompt"])]
    try:
        with emit.session() as db:
            res, _dec = invoke.complete(db, auth, msgs, model_id=run["model_id"], task_type="eval",
                                        task_id=emit.task_id, temperature=0.0)
    except _PROPAGATE:
        raise
    except AppError as exc:
        return ModelOutput(None, error=f"model unavailable: {exc.code}: {exc.message}"[:300])
    except Exception as exc:  # noqa: BLE001 - provider failure => item error, never a fabricated answer
        return ModelOutput(None, error=f"model call failed: {type(exc).__name__}: {exc}"[:300])
    tokens = res.usage.total_tokens if res.usage else None
    return ModelOutput(res.text, bool(res.simulated), res.label or res.model, tokens)


_HAS_TEST_FN = re.compile(r"^\s*def test_", re.MULTILINE)


def as_pytest(tests: str) -> str:
    """The sandbox runs the tests under pytest, which collects nothing from module-level asserts (and the sandbox then
    correctly reports 0 tests as a failure). Dataset tests written as plain asserts are wrapped in one test function;
    tests that already define `test_*` functions are left untouched."""
    if _HAS_TEST_FN.search(tests):
        return tests
    body = "\n".join(("    " + ln) if ln.strip() else ln for ln in tests.splitlines())
    return f"def test_solution():\n{body}\n"


def run_unit_tests(emit: Any, auth: AuthContext, item: dict[str, Any], output: str, timeout: float) -> ItemCheck:
    sandbox = registry.get_service("sandbox")
    if sandbox is None:
        return ItemCheck(verdict="error", detail="sandbox module unavailable: coding item not executed")
    tests = item["checker"].get("tests")
    if not isinstance(tests, str) or not tests.strip():
        return ItemCheck(verdict="error", detail="dataset item has no unit tests")
    code = extract_code(output)
    req = SandboxRequest(code=code, tests=as_pytest(tests),
                         timeout_seconds=min(max(timeout, 0.1), 120), purpose="eval")
    try:
        with emit.session() as db:
            res = sandbox.run(db, auth, req)
    except _PROPAGATE:
        raise
    except AppError as exc:
        return ItemCheck(verdict="error", detail=f"sandbox denied or failed: {exc.code}: {exc.message}"[:300])
    except Exception as exc:  # noqa: BLE001
        return ItemCheck(verdict="error", detail=f"sandbox failure: {type(exc).__name__}: {exc}"[:300])
    t = res.tests
    summary = f" tests passed={t.passed} failed={t.failed} errors={t.errors}" if t else ""
    if res.status == SandboxRunStatus.succeeded:
        return ItemCheck(verdict="passed", detail="sandbox: succeeded;" + summary)
    if res.status in (SandboxRunStatus.failed, SandboxRunStatus.timeout):
        return ItemCheck(verdict="failed", detail=f"sandbox: {res.status.value};{summary}"[:400])
    return ItemCheck(verdict="error",
                     detail=f"sandbox {res.status.value}: {res.refused_reason or res.stderr[:200]}"[:400])


def evaluate_item(emit: Any, auth: AuthContext, run: dict[str, Any], suite: suites.Suite,
                  item: dict[str, Any]) -> tuple[ItemCheck, ModelOutput, float]:
    t0 = time.perf_counter()
    out = ask_model(emit, auth, run, item)
    latency = (time.perf_counter() - t0) * 1000
    if out.text is None:
        return ItemCheck(verdict="error", detail=out.error or "no model output"), out, latency
    if suite.plugin is not None:
        try:
            chk = suite.plugin.check(item, out.text)
            return ItemCheck(verdict=str(chk.verdict), detail=chk.detail), out, latency
        except Exception as exc:  # noqa: BLE001
            return ItemCheck(verdict="error", detail=f"suite check failed: {type(exc).__name__}"), out, latency
    if item["checker"].get("kind") == CheckerKind.unit_tests.value:
        return run_unit_tests(emit, auth, item, out.text, run["timeout"]), out, latency
    return check_item(item, out.text), out, latency


def _fail(emit: Any, run_id: Any, exc: BaseException, simulated: bool) -> None:
    with emit.session() as db:
        row = db.get(EvalBenchRun, run_id)
        if row is not None and row.state != "cancelled":
            row.state = "cancelled" if isinstance(exc, Cancelled) else "failed"
            row.error = f"{type(exc).__name__}: {exc}"[:500]
            row.finished_at = utcnow()
            row.simulated = row.simulated or simulated


def execute_run(ctx: ExecutionContext, emit: Any, run_id: Any) -> dict[str, Any]:
    auth = ctx.auth
    with emit.session() as db:
        row = db.execute(select(EvalBenchRun).where(EvalBenchRun.id == run_id,
                                                    EvalBenchRun.tenant_id == auth.tenant_id)).scalar_one_or_none()
        if row is None:
            raise LookupError("eval run not found")
        if row.state == "cancelled":
            return {"run_id": str(run_id), "state": "cancelled"}
        row.state = "running"
        run = {"agent_key": row.agent_key, "model_id": row.model_id,
               "timeout": float(row.params.get("timeout", 30.0)), "plan": row.plan}
        simulated = bool(row.simulated)
        done = {(i.suite_key, i.item_id) for i in db.execute(
            select(EvalBenchItem).where(EvalBenchItem.run_id == run_id)).scalars()}
    total = sum(len(m["item_ids"]) for m in run["plan"].values())
    n_done, label = len(done), None
    catalog = suites.all_suites()
    try:
        for key, meta in sorted(run["plan"].items()):
            suite = catalog.get(key)
            by_id = {i["id"]: i for i in (suite.items if suite else [])}
            for item_id in meta["item_ids"]:
                if (key, item_id) in done:
                    continue
                ctx.check()
                with emit.session() as db:
                    state = db.execute(select(EvalBenchRun.state).where(EvalBenchRun.id == run_id)).scalar_one()
                if state == "cancelled":
                    return {"run_id": str(run_id), "state": "cancelled"}
                item = by_id.get(item_id)
                if suite is None or item is None:
                    chk, out, lat = (ItemCheck(verdict="error", detail="suite/item no longer registered"),
                                     ModelOutput(None), 0.0)
                else:
                    chk, out, lat = evaluate_item(emit, auth, run, suite, item)
                simulated = simulated or out.simulated
                label = label or out.label
                with emit.session() as db:
                    db.add(EvalBenchItem(tenant_id=auth.tenant_id, run_id=run_id, suite_key=key, item_id=item_id,
                                         verdict=chk.verdict, expected=(item or {}).get("expected"),
                                         actual=out.text[:4000] if out.text is not None else None,
                                         detail=chk.detail[:1000], latency_ms=round(lat, 2), tokens=out.tokens))
                n_done += 1
                emit.progress(n_done / max(total, 1), f"{key}: {item_id}")
    except BaseException as exc:
        _fail(emit, run_id, exc, simulated)
        raise
    with emit.session() as db:
        row = db.get(EvalBenchRun, run_id)
        scores = suite_scores(db, row) if row else []
        if row is not None and row.state != "cancelled":
            row.state, row.finished_at = "completed", utcnow()
            row.simulated, row.model_label = row.simulated or simulated, row.model_label or label
    return {"run_id": str(run_id), "state": "completed", "overall": overall(scores), "simulated": simulated,
            "executed": sum(s.executed for s in scores), "errors": sum(s.errors for s in scores)}
