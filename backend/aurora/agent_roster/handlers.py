"""The 12 roster handlers. Signature: handler(env, input_text, context) -> dict (always with `summary`/`confidence`).

Rules every handler follows: model output is advisory text that is parsed and validated, never executed or trusted;
evidence/tool output is wrapped as untrusted data; anything an unavailable dependency would have produced is reported
as unavailable, never invented."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

import numpy as np

from ..contracts.agent_roster import ROSTER_KEYS
from ..contracts.memory import MemoryCreate, RecordKind, SourceRef, Verification
from ..contracts.sandbox import SandboxRequest
from ..errors import AppError, BadRequest, Unavailable
from . import ports, textparse
from .env import AgentDenied, Env, Evidence, untrusted

Handler = Callable[[Env, str, dict[str, Any]], dict[str, Any]]


def _int(ctx: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
    v = ctx.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int):
        raise BadRequest(f"context.{key} must be an integer")
    return max(lo, min(hi, v))


def _evidence_block(items: list[Evidence]) -> str:
    return "\n".join(untrusted(f"{e.id} ({e.kind}) {e.title}", e.text, 1200) for e in items) or "(no evidence)"


def _memory_evidence(env: Env, query: str, k: int, start: int = 1) -> list[Evidence]:
    out: list[Evidence] = []
    for t in env.memory_search(query, k):
        text = env.clean(t["text"], "memory")
        if text is not None:
            out.append(Evidence(f"E{start + len(out)}", "memory", t["title"], text, t["ref"],
                                {"verification": t["verification"]}))
    return out


def _document_evidence(env: Env, query: str, k: int, start: int = 1) -> list[Evidence]:
    out: list[Evidence] = []
    for t in env.document_search(query, k):
        text = env.clean(t["text"], "document")
        if text is not None:
            out.append(Evidence(f"E{start + len(out)}", "document", t["title"] or "document chunk", text, t["ref"],
                                {"citation": t.get("citation")}))
    return out


def _source_evidence(env: Env, query: str, limit: int, names: list[str] | None, start: int = 1,
                     ) -> tuple[list[Evidence], list[dict[str, str]]]:
    env.require("research.search")
    plugins = ports.research_sources()
    status: list[dict[str, str]] = []
    ev: list[Evidence] = []
    if not plugins:
        return ev, [{"source": "*", "status": "unavailable", "detail": "no research source adapters registered"}]
    for name, src in sorted(plugins.items()):
        if names and name not in names:
            continue
        env.checkpoint()
        try:
            res = src.search(query, limit=limit)
        except Exception as exc:  # noqa: BLE001 - one failing source never sinks the run
            status.append({"source": name, "status": "error", "detail": type(exc).__name__})
            continue
        st = getattr(getattr(res, "status", None), "value", str(getattr(res, "status", "ok")))
        status.append({"source": name, "status": st, "detail": str(getattr(res, "detail", ""))[:200]})
        for rec in getattr(res, "records", [])[:limit]:
            text = env.clean(f"{rec.title}\n{rec.abstract}", "research_source")
            if text is None:
                continue
            ref = rec.doi or rec.url or rec.external_id
            ev.append(Evidence(f"E{start + len(ev)}", "source", rec.title, text, ref,
                               {"source": str(getattr(rec.source, "value", rec.source)),
                                "external_id": rec.external_id, "doi": rec.doi, "url": rec.url,
                                "authors": rec.authors[:6], "license": rec.license,
                                "attribution": rec.attribution}))
    return ev, status


def _check_citations(text: str, evidence: list[Evidence]) -> tuple[list[str], list[str]]:
    known = {e.id for e in evidence}
    cited = list(dict.fromkeys(re.findall(r"\[(E\d+)\]", text)))
    return [c for c in cited if c in known], [c for c in cited if c not in known]


# ---- 1. researcher -------------------------------------------------------------------------------------------------
def researcher(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    limit = _int(ctx, "limit", 5, 1, 20)
    names = ctx.get("sources")
    ev, status = _source_evidence(env, text, limit, names if isinstance(names, list) else None)
    if "document.search" in env.scopes:
        ev += _document_evidence(env, text, limit, start=len(ev) + 1)
    ev += _memory_evidence(env, text, limit, start=len(ev) + 1)
    urls = ctx.get("urls") or []
    for url in urls[:3] if isinstance(urls, list) else []:
        res = env.tool("web_fetch", {"url": str(url)})
        if env.ok(res):
            for t in env.tool_texts(res)[:1]:
                c = env.clean(t["text"], "web")
                if c is not None:
                    ev.append(Evidence(f"E{len(ev) + 1}", "web", str(url), c, str(url)))
    out: dict[str, Any] = {"confidence": None, "evidence": [e.public() for e in ev], "source_status": status,
                           "citations": [], "invalid_citations": []}
    if not ev:
        out["summary"] = "No evidence was found for this question; nothing is claimed."
        return out
    answer = env.complete(f"Question: {text}\n\nEvidence:\n{_evidence_block(ev)}\n\nAnswer citing [E#] only.",
                          task_type="summarize")
    good, bad = _check_citations(answer, ev)
    out["summary"] = answer.strip()
    out["citations"] = [e.public() for e in ev if e.id in good]
    out["invalid_citations"] = bad  # cited ids that match no retrieved evidence: flagged, never resolved
    if bad:
        out["warning"] = "model cited identifiers that were not retrieved; they are NOT valid citations"
    if not good:
        out["warning"] = "answer carries no valid citation; treat as uncited"
    return out


# ---- 2. scientific ---------------------------------------------------------------------------------------------------
def scientific(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    ev = _memory_evidence(env, text, 5)
    status: list[dict[str, str]] = []
    if ctx.get("use_sources"):
        more, status = _source_evidence(env, text, 3, None, start=len(ev) + 1)
        ev += more
    raw = env.complete(f"Topic: {text}\n\nBackground evidence:\n{_evidence_block(ev)}\n\nPropose hypotheses.",
                       task_type="reasoning")
    hyps = []
    for ln in textparse.tagged_lines(raw, "HYPOTHESIS")[:8]:
        stmt, _, free = textparse.pipe_fields(ln)
        test = next((f.split(":", 1)[1].strip() for f in free if f.lower().startswith("test:")), None)
        hyps.append({"statement": stmt, "proposed_test": test, "origin": "AURORA-generated",
                     "verification": "unverified"})
    out: dict[str, Any] = {"hypotheses": hyps, "evidence": [e.public() for e in ev], "source_status": status,
                           "confidence": None, "design_notes": raw.strip() if not hyps else None}
    checks = ctx.get("checks")
    if isinstance(checks, list):
        out["calculations"] = []
        for expr in checks[:5]:
            try:
                r = env.tool("calculator", {"expression": str(expr)})
                out["calculations"].append({"expression": str(expr), "status": r.status.value,
                                            "result": env.calc_value(r)})
            except AgentDenied as exc:  # e.g. the agent holds no tools.execute scope: reported, not faked
                out["calculations"].append({"expression": str(expr), "status": "denied", "error": exc.message})
    sim = ctx.get("simulate")
    if isinstance(sim, dict) and sim.get("domain"):
        res = env.simulate(str(sim["domain"]), dict(sim.get("params") or {}), int(sim.get("seed", 0)))
        out["simulation"] = {"kind": "simulation, not an experiment", "summary": res.summary}
    if ctx.get("request_review") and hyps:
        out["review"] = env.request_review("Hypotheses proposed by Scientific agent",
                                           f"{len(hyps)} AURORA-generated hypotheses", {"hypotheses": hyps})
    out["summary"] = (f"{len(hyps)} AURORA-generated hypothesis(es), all unverified." if hyps
                      else "Model output contained no parseable hypotheses; raw notes returned unverified.")
    return out


# ---- 3. programmer ---------------------------------------------------------------------------------------------------
def programmer(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    code = ctx.get("code") if isinstance(ctx.get("code"), str) else None
    generated = False
    if code is None:
        reply = env.complete(f"Task: {text}\nWrite the code.", task_type="code")
        code = textparse.extract_code(reply)
        generated = True
        if code is None:
            return {"summary": "Model reply contained no code block; nothing was executed.", "confidence": None,
                    "code": None, "executed": False, "generated": True}
    tests = ctx.get("tests") if isinstance(ctx.get("tests"), str) else None
    out: dict[str, Any] = {"code": code, "tests": tests, "generated": generated, "confidence": None,
                           "executed": False, "sandbox": "not_run"}
    try:
        res = env.sandbox_run(SandboxRequest(code=code, tests=tests, purpose="manual",
                                             timeout_seconds=float(min(ctx.get("timeout_seconds", 10), 60))))
    except Unavailable as exc:
        out["sandbox"] = "unavailable"
        out["summary"] = f"Code produced but NOT executed: {exc.message}"
        return out
    out["executed"] = res.status.value in ("succeeded", "failed", "timeout")
    out["sandbox"] = res.status.value
    out["sandbox_result"] = {"status": res.status.value, "exit_code": res.exit_code, "stdout": res.stdout[:4000],
                             "stderr": res.stderr[:4000], "refused_reason": res.refused_reason,
                             "guarantees": res.guarantees.model_dump(mode="json") if res.guarantees else None,
                             "tests": res.tests.model_dump(mode="json") if res.tests else None}
    out["summary"] = f"Sandbox run {res.status.value}" + (f" (exit {res.exit_code})" if res.exit_code is not None else "")
    return out


# ---- 4. data analyst -------------------------------------------------------------------------------------------------
def _series_stats(vals: list[float]) -> dict[str, Any]:
    a = np.asarray(vals, dtype=float)
    n = int(a.size)
    s: dict[str, Any] = {"n": n, "mean": float(a.mean()), "median": float(np.median(a)), "min": float(a.min()),
                         "max": float(a.max()), "sum": float(a.sum())}
    if n >= 2:
        sd = float(a.std(ddof=1))
        sem = sd / math.sqrt(n)
        s.update(std=sd, sem=sem, ci95_normal_approx=[s["mean"] - 1.96 * sem, s["mean"] + 1.96 * sem],
                 q25=float(np.percentile(a, 25)), q75=float(np.percentile(a, 75)),
                 uncertainty_note="95% interval uses a normal approximation; unreliable for small n or skewed data")
    else:
        s.update(std=None, sem=None, ci95_normal_approx=None, uncertainty_note="n < 2: no uncertainty estimate possible")
    return s


def data_analyst(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    data = ctx.get("data")
    origin = "context.data"
    if data is None:
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
        data, origin = ({"values": nums} if nums else None), "numbers parsed from input text"
    series: dict[str, list[float]] = {}
    if isinstance(data, list):
        series = {"values": data}
    elif isinstance(data, dict):
        series = {str(k): v for k, v in data.items()}
    clean: dict[str, list[float]] = {}
    for k, v in series.items():
        if not isinstance(v, list) or not v or len(v) > 100_000:
            raise BadRequest(f"series '{k}' must be a non-empty list of numbers (<= 100000)")
        try:
            vals = [float(x) for x in v]
        except (TypeError, ValueError) as exc:
            raise BadRequest(f"series '{k}' contains a non-numeric value") from exc
        if not all(math.isfinite(x) for x in vals):
            raise BadRequest(f"series '{k}' contains NaN/inf")
        clean[k] = vals
    if not clean:
        raise BadRequest("no numeric data: pass context.data (list or {name: list}) or numbers in the input")
    stats = {k: _series_stats(v) for k, v in clean.items()}
    out: dict[str, Any] = {"data_origin": origin, "statistics": stats, "confidence": None}
    names = list(clean)
    if len(names) >= 2 and len(clean[names[0]]) == len(clean[names[1]]) and len(clean[names[0]]) >= 3:
        x, y = np.asarray(clean[names[0]]), np.asarray(clean[names[1]])
        denom = float(x.std() * y.std())
        out["correlation"] = {"between": names[:2], "pearson_r": float(np.corrcoef(x, y)[0, 1]) if denom else None,
                              "n": int(x.size), "note": "association only; no causal claim"}
    parts = [f"{k}: n={s['n']}, mean={s['mean']:.6g}, median={s['median']:.6g}"
             + (f", std={s['std']:.6g}" if s["std"] is not None else ", no uncertainty (n<2)") for k, s in stats.items()]
    out["summary"] = "; ".join(parts)
    if ctx.get("narrative"):
        out["narrative"] = env.try_complete(f"Question: {text}\nStatistics (computed, authoritative): {out['statistics']}",
                                            task_type="summarize")
    return out


# ---- 5. reasoning ----------------------------------------------------------------------------------------------------
def reasoning(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    mem = _memory_evidence(env, text, 3) if ctx.get("use_memory") else []
    raw = env.complete(f"Problem: {text}\n\nBackground:\n{_evidence_block(mem)}", task_type="reasoning")
    steps = [s[:240] for s in textparse.tagged_lines(raw, "STEP")[:12]]
    calcs = textparse.tagged_lines(raw, "CALC")[:5]
    answers = textparse.tagged_lines(raw, "ANSWER")
    checks = []
    for expr in calcs:
        r = env.tool("calculator", {"expression": expr})
        checks.append({"expression": expr, "status": r.status.value,
                       "result": env.calc_value(r), "error": r.error})
    answer = answers[-1][:1000] if answers else None
    return {"answer": answer, "trace_summary": steps,
            "trace_note": "summary of key steps only; raw reasoning is not exposed",
            "tool_checks": checks, "confidence": None,
            "summary": answer or "No explicit ANSWER line was produced by the model.",
            "unverified_calculations": [c["expression"] for c in checks if c["status"] != "succeeded"]}


# ---- 6. planning -----------------------------------------------------------------------------------------------------
def validate_plan(steps: list[dict[str, Any]], max_steps: int) -> list[str]:
    errs: list[str] = []
    if not steps:
        return ["no steps"]
    if len(steps) > max_steps:
        errs.append(f"{len(steps)} steps exceeds the limit of {max_steps}")
    ids = [s["id"] for s in steps]
    if len(set(ids)) != len(ids):
        errs.append("duplicate step ids")
    for s in steps:
        if s["owner"] not in ROSTER_KEYS or s["owner"] == "planning":
            errs.append(f"step {s['id']}: unknown or disallowed owner '{s['owner']}'")
        for d in s["depends_on"]:
            if d not in ids:
                errs.append(f"step {s['id']}: dependency {d} does not exist")
            elif d >= s["id"]:
                errs.append(f"step {s['id']}: dependency {d} must precede it (cycle/forward reference)")
    return errs


def planning(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    max_steps = _int(ctx, "max_steps", 8, 1, 20)
    env.require("policy.read")
    mem = _memory_evidence(env, text, 3) if ctx.get("use_memory") else []
    asked = ctx.get("allowed_agents")  # an orchestrator can narrow (never widen) the owners the plan may use
    owners = [k for k in ROSTER_KEYS if k != "planning" and (not isinstance(asked, list) or not asked or k in asked)]
    raw = env.complete(f"Goal: {text}\nAt most {max_steps} steps. Allowed owners: "
                       f"{', '.join(owners)}.\n\nBackground:\n{_evidence_block(mem)}",
                       task_type="reasoning")
    steps = textparse.plan_steps(raw)
    errs = validate_plan(steps, max_steps)
    if errs:
        return {"plan": [], "valid": False, "errors": errs, "confidence": None,
                "summary": "Model output did not yield a valid plan: " + "; ".join(errs[:3]),
                "_status": "failed"}
    return {"plan": steps, "valid": True, "errors": [], "confidence": None,
            "summary": f"Validated {len(steps)}-step plan (owners: {sorted({s['owner'] for s in steps})})."}


# ---- 7. memory -------------------------------------------------------------------------------------------------------
def memory(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    op = str(ctx.get("op", "search"))
    if op == "note":
        env.require("memory.write_unverified")
        from ..memory import service as mem_service

        content = str(ctx.get("note") or text)
        rec = mem_service.create_record(env.db, env.ctx, MemoryCreate(
            content=content, kind=RecordKind.note, verification=Verification.unverified,
            source=SourceRef(type="model", ref=f"agent:{env.spec.key}", note=f"run {env.run_id}"),
            tags=["agent-note", env.spec.key]))
        return {"op": "note", "record_id": str(rec.id), "verification": str(rec.verification.value),
                "status": str(getattr(rec.status, "value", rec.status)), "confidence": None,
                "summary": f"Stored as {rec.verification.value} model-sourced note; verification stays human/source-driven."}
    if op != "search":
        raise BadRequest("context.op must be 'search' or 'note'")
    k = _int(ctx, "k", 5, 1, 20)
    ev = _memory_evidence(env, text, k)
    docs = _document_evidence(env, text, k, start=len(ev) + 1) if "document.search" in env.scopes else []
    allev = ev + docs
    return {"op": "search", "results": [{**e.public(), "text": e.text[:600], "untrusted": True} for e in allev],
            "confidence": None, "summary": f"{len(allev)} result(s) retrieved (untrusted data)."}


# ---- 8. evaluation ---------------------------------------------------------------------------------------------------
def evaluation(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    crit = ctx.get("criteria")
    if not isinstance(crit, list) or not crit:
        raise BadRequest("context.criteria must be a non-empty list of {name, weight?, description?}")
    crit = [c for c in crit[:12] if isinstance(c, dict) and str(c.get("name", "")).strip()]
    if not crit:
        raise BadRequest("context.criteria entries need a 'name'")
    subject = str(ctx.get("output") or text)
    rubric = "\n".join(f"- {c['name']}: {c.get('description', '')}" for c in crit)
    raw = env.complete(f"Rubric:\n{rubric}\n\nOutput under evaluation:\n{untrusted('output', subject, 6000)}",
                       task_type="reasoning")
    scores: dict[str, dict[str, Any]] = {}
    for ln in raw.splitlines():
        m = re.match(r"^\s*[-*\d.)\s]*\**SCORE\**\s+(.+?)\s*:\s*(-?\d+(?:\.\d+)?)\s*(?:\|\s*(.*))?$", ln, re.IGNORECASE)
        if m:
            scores[m.group(1).strip().lower()] = {"score": max(0.0, min(10.0, float(m.group(2)))),
                                                  "reason": (m.group(3) or "")[:300]}
    rows, wsum, acc = [], 0.0, 0.0
    for c in crit:
        name, w = str(c["name"]), float(c.get("weight", 1.0) or 1.0)
        s = scores.get(name.lower())
        rows.append({"criterion": name, "weight": w, "score": s["score"] if s else None,
                     "reason": s["reason"] if s else None})
        if s:
            wsum += w
            acc += w * s["score"]
    overall = acc / wsum if wsum else None
    unscored = [r["criterion"] for r in rows if r["score"] is None]
    needs_review = bool(unscored) or (overall is not None and "review_below" in ctx
                                      and overall < float(ctx["review_below"]))
    out: dict[str, Any] = {"scores": rows, "overall": overall, "scale": "0-10 weighted mean of scored criteria",
                           "unscored": unscored, "needs_review": needs_review, "confidence": None,
                           "summary": (f"Overall {overall:.2f}/10 over {len(rows) - len(unscored)} of {len(rows)} criteria"
                                       if overall is not None else "No criterion could be scored")}
    if needs_review and ctx.get("escalate"):
        out["review"] = env.request_review("Evaluation flagged for review", out["summary"], {"scores": rows})
    return out


# ---- 9. security (advisory) ------------------------------------------------------------------------------------------
def security(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    env.require("policy.read")
    from ..contracts.common import RiskLevel
    from ..contracts.security import Decision, ScanVerdict
    from ..security import service as sec

    scan = sec.scan_text(env.db, env.ctx, text, source="agent_security_review")
    out: dict[str, Any] = {
        "advisory_only": True, "cannot_grant_permissions": True, "confidence": None,
        "scan": {"verdict": scan.verdict.value, "rules": sorted({f.rule for f in scan.findings})},
        "decisions": [],
    }
    actions = ctx.get("actions") or []
    if isinstance(actions, list) and actions:
        specs = [sec.PolicySpec(p.id, p.name, p.action_pattern, RiskLevel(p.risk_level), Decision(p.decision),
                                       p.enabled) for p in sec.list_policies(env.db, env.ctx)]
        for a in actions[:20]:
            r = sec.evaluate_policies(str(a), specs, sec.tool_allowlist)  # read-only: no approval created
            out["decisions"].append({"action": str(a), "decision": r.decision.value, "risk": r.risk.value,
                                     "reasons": list(r.reasons)})
    risky = scan.verdict != ScanVerdict.clean or any(d.get("decision") in ("deny", "require_approval")
                                                      for d in out["decisions"])
    out["risk_flag"] = risky
    out["summary"] = (f"Scan verdict: {scan.verdict.value}; {len(out['decisions'])} policy decision(s) read. "
                      "Advisory only.")
    return out


# ---- 10. innovation --------------------------------------------------------------------------------------------------
def innovation(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    ev = _memory_evidence(env, text, 4)
    status: list[dict[str, str]] = []
    if ctx.get("use_sources"):
        more, status = _source_evidence(env, text, 3, None, start=len(ev) + 1)
        ev += more
    raw = env.complete(f"Challenge: {text}\n\nBackground:\n{_evidence_block(ev)}\nGive up to 6 ideas.", task_type="reasoning")
    ideas: list[dict[str, Any]] = []
    for ln in textparse.tagged_lines(raw, "IDEA")[:6]:
        title, nums, free = textparse.pipe_fields(ln)
        dims = {d: min(5.0, max(1.0, nums[d])) for d in ("novelty", "feasibility", "impact") if d in nums}
        score = sum(dims.values()) / len(dims) if len(dims) == 3 else None
        ideas.append({"title": title, "scores": dims, "rank_score": score, "rationale": " ".join(free)[:300],
                      "origin": "AURORA-generated", "requires_human_review": True})
    ideas.sort(key=lambda i: (i["rank_score"] is None, -(i["rank_score"] or 0)))
    for i, it in enumerate(ideas, 1):
        it["rank"] = i
    out: dict[str, Any] = {"ideas": ideas, "evidence": [e.public() for e in ev], "source_status": status,
                           "confidence": None, "rank_note": "mean of model-provided 1-5 ratings; not a validation",
                           "summary": f"{len(ideas)} idea(s), ranked by self-reported ratings; human review required."}
    if not ideas:
        out["notes_raw"] = raw.strip()[:2000]
    proto = ctx.get("prototype_code")
    if isinstance(proto, str):
        try:
            r = env.sandbox_run(SandboxRequest(code=proto, purpose="innovation"))
            out["prototype"] = {"status": r.status.value, "exit_code": r.exit_code, "stdout": r.stdout[:2000],
                                "stderr": r.stderr[:2000]}
        except Unavailable as exc:
            out["prototype"] = {"status": "unavailable", "detail": exc.message}
    if ctx.get("request_review") and ideas:
        out["review"] = env.request_review("Ideas from Innovation agent", out["summary"], {"ideas": ideas})
    return out


# ---- 11. simulation --------------------------------------------------------------------------------------------------
def simulation(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    env.require("simulation.run")
    domain = ctx.get("domain")
    domains = sorted(ports.sim_domains())
    if not isinstance(domain, str) or not domain:
        raise BadRequest("context.domain is required", details={"available_domains": domains})
    params = ctx.get("params") or {}
    if not isinstance(params, dict):
        raise BadRequest("context.params must be an object")
    seed = _int(ctx, "seed", 0, 0, 2**31 - 1)
    dom = ports.sim_domains().get(domain)
    assumptions = None
    if dom is not None:
        try:
            assumptions = dom.describe().assumptions
            params = dom.validate_params(dict(params))
        except ValueError as exc:
            raise BadRequest(f"invalid simulation parameters: {exc}") from exc
    res = env.simulate(domain, params, seed)
    series = {k: {"n": len(v), "first": v[0], "last": v[-1], "min": min(v), "max": max(v)}
              for k, v in res.series.items() if v}
    out: dict[str, Any] = {"mode": "simulation", "label": "results of a model, not the real system", "domain": domain,
                           "params": params, "seed": seed, "assumptions": assumptions, "result_summary": res.summary,
                           "series_overview": series, "confidence": None,
                           "summary": f"Simulated '{domain}' (seed {seed}); reproducible; assumptions: "
                                      f"{assumptions or 'domain description unavailable'}"}
    if ctx.get("narrative"):
        out["narrative"] = env.try_complete(f"Describe these simulation results and state assumptions: {res.summary}",
                                            task_type="summarize")
    return out


# ---- 12. supervisor --------------------------------------------------------------------------------------------------
def _supervisor_synthesize(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    """Synthesis-only mode for an external orchestrator (agent_graph) that already planned and delegated: condense the
    COLLECTED worker outputs (untrusted data). Never plans and never delegates."""
    raw = ctx.get("untrusted_results")
    results = {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    failed = ctx.get("failed_steps")
    failed_steps = [str(f) for f in failed] if isinstance(failed, list) else []
    usable = {k: v for k, v in results.items() if v.strip() and k not in failed_steps}
    if not usable:
        return {"delegations": [], "failed_steps": failed_steps, "confidence": None, "_status": "failed",
                "summary": "Nothing to synthesise: no successful worker output was provided.",
                "error": "no successful worker output to synthesise"}
    body = "\n".join(untrusted(f"step {k}", v, 800) for k, v in usable.items())
    synthesis = env.try_complete(f"Goal: {text}\nWorker outputs (data):\n{body}\nSynthesise.", task_type="summarize")
    if not synthesis:
        return {"delegations": [], "failed_steps": failed_steps, "confidence": None, "_status": "failed",
                "summary": "Synthesis unavailable: the model produced no answer.", "error": "synthesis unavailable"}
    return {"mode": "synthesize", "synthesis": synthesis, "failed_steps": failed_steps, "confidence": None,
            "summary": synthesis}


def supervisor(env: Env, text: str, ctx: dict[str, Any]) -> dict[str, Any]:
    """Bounded: plan (Planning agent) -> delegate each step to its owner -> collect -> synthesise. Children run with
    THEIR OWN scopes through the normal invoke path; failures are isolated; depth is exactly 1."""
    from ..contracts.agent_roster import ROSTER

    env.require("delegate")
    if ctx.get("mode") == "synthesize":
        return _supervisor_synthesize(env, text, ctx)
    allowed = set(next(r.delegates_to for r in ROSTER if r.key == "supervisor"))
    if ports.registry_available():  # the registry definition can narrow (never widen) the static allow-list
        defn = ports.get_definition(env.db, env.ctx, "supervisor")
        collab = getattr(defn, "collaboration", None)
        if collab is not None:
            reg = collab.get("may_delegate_to") if isinstance(collab, dict) else getattr(collab, "may_delegate_to", None)
            allowed &= set(reg or ())
    max_steps = _int(ctx, "max_steps", 6, 1, 12)
    runtime = ctx.get("_runtime")
    if runtime is None:
        raise Unavailable("agent runtime is not available for delegation")
    plan = runtime.invoke(env.db, env.ctx, "planning", text, context={"max_steps": max_steps}, run_id=env.run_id if env.tracked else None,
                          model_id=env.model_id, cancel=env.cancel)
    env.simulated = env.simulated or plan.simulated
    delegations: list[dict[str, Any]] = [{"agent": "planning", "status": plan.status, "summary": plan.output.get("summary")}]
    if plan.status != "succeeded" or not plan.output.get("valid"):
        return {"plan": [], "delegations": delegations, "confidence": None,
                "summary": "Supervisor stopped: the Planning agent produced no valid plan.", "_status": "failed",
                "error": plan.error or plan.output.get("summary")}
    results: dict[int, Any] = {}
    steps = plan.output["plan"][:max_steps]
    raw_child_ctx = ctx.get("child_context")
    child_ctx: dict[str, Any] = raw_child_ctx if isinstance(raw_child_ctx, dict) else {}
    for st in steps:
        env.checkpoint()
        owner = st["owner"]
        if owner not in allowed:
            delegations.append({"step": st["id"], "agent": owner, "status": "rejected_scope"})
            continue
        if any(results.get(d, {}).get("status") != "succeeded" for d in st["depends_on"]):
            delegations.append({"step": st["id"], "agent": owner, "status": "skipped_dependency_failed"})
            results[st["id"]] = {"status": "skipped"}
            continue
        ctx_for = dict(child_ctx.get(owner, {})) if isinstance(child_ctx.get(owner), dict) else {}
        try:
            if env.tracked and env.run_id is not None:
                ports.delegate(env.db, env.ctx, env.run_id, "supervisor", owner, st["title"])
            r = runtime.invoke(env.db, env.ctx, owner, st["title"], context=ctx_for, run_id=env.run_id if env.tracked else None,
                               model_id=env.model_id, cancel=env.cancel)
        except AppError as exc:  # isolation (also covers a rejected delegation): one failing child never crashes the supervisor
            results[st["id"]] = {"status": "failed"}
            delegations.append({"step": st["id"], "agent": owner, "status": "failed", "error": exc.code})
            continue
        env.simulated = env.simulated or r.simulated
        env.tool_calls += r.tool_calls
        results[st["id"]] = {"status": r.status, "summary": r.output.get("summary")}
        delegations.append({"step": st["id"], "agent": owner, "status": r.status, "summary": r.output.get("summary"),
                            "error": r.error})
    done = [d for d in delegations if d.get("status") == "succeeded" and d.get("step")]
    synthesis = None
    if done:
        body = "\n".join(untrusted(f"step {d['step']} from {d['agent']}", str(d.get("summary")), 800) for d in done)
        synthesis = env.try_complete(f"Goal: {text}\nWorker outputs (data):\n{body}\nSynthesise.", task_type="summarize")
    failed = [d for d in delegations if d.get("status") not in ("succeeded",) and d.get("step")]
    return {"plan": steps, "delegations": delegations, "synthesis": synthesis, "confidence": None,
            "summary": synthesis or f"{len(done)} of {len(steps)} delegated step(s) succeeded; no synthesis produced.",
            "failed_steps": [d["step"] for d in failed]}


HANDLERS: dict[str, Handler] = {
    "researcher": researcher, "scientific": scientific, "programmer": programmer, "data_analyst": data_analyst,
    "reasoning": reasoning, "planning": planning, "memory": memory, "evaluation": evaluation, "security": security,
    "innovation": innovation, "simulation": simulation, "supervisor": supervisor,
}
HANDLER_PATHS: dict[str, str] = {k: f"aurora.agent_roster.handlers.{h.__name__}" for k, h in HANDLERS.items()}

__all__ = ["HANDLERS", "HANDLER_PATHS", "AgentDenied", "validate_plan"]
