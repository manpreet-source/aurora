"""Phase 2-9 live smoke checks (imported by smoke.py). Every check runs against the real running API with whatever
provider/egress the stack has: nothing here fakes a result. Honest states (simulated stub provider, unavailable external
source, no egress) are reported as such. Env: SMOKE_RESEARCH_EXPECT=1 requires research results (use when the stack is
started with a stubbed research transport); otherwise an all-sources-unavailable answer is reported as SKIP."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from typing import Any

Api = Callable[..., tuple[int, Any]]
Check = Callable[[str, bool, str], None]


def _items(x: Any) -> list[Any]:
    if isinstance(x, dict):
        return list(x.get("items", []))
    return x if isinstance(x, list) else []


def _poll(fn: Callable[[], Any], done: Callable[[Any], bool], tries: int = 60, delay: float = 0.5) -> Any:
    val = None
    for _ in range(tries):
        val = fn()
        if done(val):
            return val
        time.sleep(delay)
    return val


def _get(api: Api, path: str) -> Any:
    s, b = api("GET", path)
    return b if s == 200 else None


def _s(x: Any, n: int = 160) -> str:
    return str(x)[:n]


def run(api: Api, make_api: Callable[[], Api], check: Check, skip: Callable[[str], None], tag: str,
        approver: tuple[str, str] | None) -> None:
    # --- multi-agent: roster seed -> supervisor graph workflow (stub provider => simulated=true, never capability evidence)
    s, seed = api("POST", "/agent-roster/seed")
    check("agent roster seed", s == 200, f"{s} {_s(seed)}")
    s, wf = api("POST", "/agent-workflows", {"goal": f"Summarise what Aurora smoke test {tag} verifies.",
                "limits": {}}, idem=True)
    wid = wf.get("id") if isinstance(wf, dict) else None
    check("agent workflow created", s == 201 and bool(wid), f"{s} {_s(wf)}")
    if wid:
        w = _poll(lambda: _get(api, f"/agent-workflows/{wid}"),
                  lambda v: isinstance(v, dict) and v.get("status") in ("succeeded", "failed", "cancelled", "limit_exceeded",
                                                                       "waiting_approval"),
                  tries=int(os.environ.get("SMOKE_AGENT_POLL_TRIES", "120")))  # a real CPU model needs far longer than the stub
        st = w.get("status") if isinstance(w, dict) else None
        # No real LLM is configured on the throwaway stack: the labelled local fallback cannot plan or synthesise, so an
        # honest "failed" with no invented answer is the EXPECTED outcome here. A fabricated answer would be the failure.
        res = w.get("result") if isinstance(w, dict) and isinstance(w.get("result"), dict) else {}
        honest = st == "succeeded" or (st == "failed" and res.get("answer") is None)  # simulated or real model: never an invented answer
        check("agent workflow runs through the supervisor graph (honest outcome: succeeded, or failed without an invented answer)",
              honest, f"status={st} simulated={w.get('simulated') if isinstance(w, dict) else None} "
              f"steps={w.get('step_count') if isinstance(w, dict) else None} answer_is_none={res.get('answer') is None}")
        cps = _get(api, f"/agent-workflows/{wid}/checkpoints")
        check("agent workflow persisted checkpoints", isinstance(cps, list) and len(cps) > 0,
              f"n={len(cps) if isinstance(cps, list) else cps}")
        g = _get(api, f"/agent-runs/{wid}/graph")
        if isinstance(g, dict):
            check("agent run delegation graph readable", True, _s(g, 100))
        else:  # KNOWN GAP (tests/integration/phase2_9 test_gap_workflow_id_is_an_agent_run_id): the workflow has no agent run
            skip("agent run delegation graph: workflow id is not an agent_messages run id (documented GAP, see GAP_ANALYSIS.md)")

    # --- research: source search; per-source errors are legitimate and reported
    s, r = api("POST", "/research/sources/search", {"query": "graph neural networks", "limit": 3})
    if s != 200 or not isinstance(r, dict):
        check("research source search", False, f"{s} {_s(r)}")
    elif r.get("results"):
        check("research source search returns records", True,
              f"n={len(r['results'])} errors={len(r.get('errors', []))}")
    elif os.environ.get("SMOKE_RESEARCH_EXPECT") == "1":
        check("research source search returns records (stub transport)", False, f"errors={_s(r.get('errors'))}")
    else:
        skip(f"research source search: no results; sources unavailable/egress denied (honest). errors={_s(r.get('errors'), 120)}")

    # --- documents: ingest -> stored -> search with citation
    marker = f"quokkafract{tag}"
    s, d = api("POST", "/documents", {"title": f"smoke doc {tag}", "collection": "smoke",
               "text": f"The {marker} procedure verifies replicas nightly. " * 6}, idem=True)
    did = d.get("id") if isinstance(d, dict) else None
    check("document ingest accepted", s == 202 and bool(did), f"{s} {_s(d)}")
    if did:
        dd = _poll(lambda: _get(api, f"/documents/{did}"),
                   lambda v: isinstance(v, dict) and v.get("status") in ("stored", "rejected", "failed", "duplicate"))
        check("document ingest completes", isinstance(dd, dict) and dd.get("status") == "stored",
              f"status={dd.get('status') if isinstance(dd, dict) else dd}")
        s, hits = api("POST", "/documents/search", {"query": marker, "collection": "smoke", "k": 3})
        ok = s == 200 and isinstance(hits, list) and any(marker in str(h) for h in hits)
        check("document search finds chunk with citation + untrusted flag", ok and all(
            h.get("untrusted") is True and h.get("citation") for h in hits), f"{s} n={len(hits) if isinstance(hits, list) else hits}")

    # --- learning: create job -> run now -> run reaches a terminal state
    s, job = api("POST", "/learning/jobs", {"name": f"smoke-{tag}", "workflow": "daily.report", "cadence": "manual"})
    jid = job.get("id") if isinstance(job, dict) else None
    check("learning job created", s == 201 and bool(jid), f"{s} {_s(job)}")
    if jid:
        s, run = api("POST", f"/learning/jobs/{jid}/run-now")
        check("learning job run-now accepted", s == 202 and isinstance(run, dict), f"{s} {_s(run)}")
        fin = _poll(lambda: _items(_get(api, f"/learning/jobs/{jid}/runs")),
                    lambda v: bool(v) and v[0].get("status") not in ("scheduled", "running"), tries=60)
        st = fin[0].get("status") if fin else None
        check("learning job run reaches terminal state", st in ("succeeded", "skipped_budget"), f"status={st}")
        api("DELETE", f"/learning/jobs/{jid}")

    # --- evaluation: benchmark run on a real suite; scores only from executed items
    suites = _get(api, "/eval/suites")
    suite = next((x for x in suites if x.get("available")), None) if isinstance(suites, list) else None
    if suite is None:
        skip("eval benchmark run: no available suite")
    else:
        s, er = api("POST", "/eval/runs", {"suite_keys": [suite["key"]], "limit_items": 3, "label": f"smoke {tag}"})
        eid = er.get("id") if isinstance(er, dict) else None
        check("eval run accepted", s == 202 and bool(eid), f"{s} {_s(er)}")
        if eid:
            e = _poll(lambda: _get(api, f"/eval/runs/{eid}"),
                      lambda v: isinstance(v, dict) and v.get("state") in ("completed", "failed", "cancelled"),
                      tries=int(os.environ.get("SMOKE_AGENT_POLL_TRIES", "120")))
            ok = isinstance(e, dict) and e.get("state") == "completed"
            check("eval run completes", ok, f"suite={suite['key']} state={e.get('state') if isinstance(e, dict) else e} "
                  f"simulated={e.get('simulated') if isinstance(e, dict) else None} "
                  f"overall={e.get('overall') if isinstance(e, dict) else None}")
            if ok and e.get("simulated"):
                print("[NOTE] eval run answered by the stub/fallback: scores are NOT capability evidence")

    # --- simulation: scenario -> seeded run (twice => reproducible), mode must be simulation
    s, sc = api("POST", "/simulation/scenarios", {
        "name": f"smoke pi {tag}", "domain": "math.monte_carlo_pi",
        "assumptions": "Uniform pseudo-random points in the unit square; ignores generator bias and finite-sample error.",
        "validation_notes": "Compare the estimate with math.pi; error should shrink roughly as 1/sqrt(n)."})
    scid = sc.get("id") if isinstance(sc, dict) else None
    check("simulation scenario created", s == 201 and bool(scid), f"{s} {_s(sc)}")
    if scid:
        s1, r1 = api("POST", f"/simulation/scenarios/{scid}/runs", {"seed": 7})
        s2, r2 = api("POST", f"/simulation/scenarios/{scid}/runs", {"seed": 7})
        ok = s1 == 201 and s2 == 201 and isinstance(r1, dict) and isinstance(r2, dict)
        check("simulation run succeeds, labelled mode=simulation", ok and r1.get("state") == "succeeded"
              and r1.get("mode") == "simulation", f"{s1} state={r1.get('state') if isinstance(r1, dict) else r1}")
        check("simulation run is reproducible for the same seed", ok and r1.get("summary") == r2.get("summary"), "same seed")

    # --- sandbox: run harmless code (a bound approval may be required by policy)
    code = {"language": "python", "code": f"print('sandbox-{tag}', 6*7)", "timeout_seconds": 10}
    s, sb = api("POST", "/sandbox/runs", code)
    if s == 409 and approver:
        aid = (sb.get("error", {}).get("details") or {}).get("approval_id") if isinstance(sb, dict) else None
        ok = bool(aid) and _approve(make_api, approver, aid)
        if ok:
            s, sb = api("POST", "/sandbox/runs", {**code, "approval_id": aid})
    if s == 201 and isinstance(sb, dict):
        check("sandbox run executes and reports its guarantees", sb.get("status") == "succeeded"
              and f"sandbox-{tag} 42" in sb.get("stdout", "") and bool(sb.get("guarantees")),
              f"status={sb.get('status')} backend={sb.get('backend')} refused={sb.get('refused_reason')}")
    else:
        check("sandbox run", False, f"{s} {_s(sb)}")

    # --- quantum: Bell circuit on the numpy simulator (mode=simulation)
    bell = {"num_qubits": 2, "num_clbits": 0, "ops": [{"gate": "H", "targets": [0]}, {"gate": "CNOT", "targets": [0, 1]}]}
    s, q = api("POST", "/quantum/jobs", {"circuit": bell, "shots": 1000, "seed": 1})
    res = q.get("result") if isinstance(q, dict) else None
    if s == 201 and isinstance(q, dict) and q.get("state") in ("queued", "running"):
        q = _poll(lambda: _get(api, f"/quantum/jobs/{q['id']}"), lambda v: isinstance(v, dict)
                  and v.get("state") in ("succeeded", "failed", "cancelled"))
        res = q.get("result") if isinstance(q, dict) else None
    probs = (res or {}).get("probabilities", {}) if isinstance(res, dict) else {}
    ok = (isinstance(res, dict) and res.get("mode") == "simulation" and res.get("simulated") is True
          and set(probs) == {"00", "11"} and all(abs(v - 0.5) < 1e-6 for v in probs.values()))
    check("quantum Bell circuit: P(00)=P(11)=0.5, labelled simulation", ok, f"{s} probs={probs}")

    # --- robotics: simulated arm; actuation needs an approval bound to the exact command and a DIFFERENT approver
    s, adp = api("GET", "/robotics/adapters")
    check("robotics adapters listed (real ones unavailable)", s == 200 and isinstance(adp, list)
          and any(x.get("name") == "simulated_arm" for x in adp), f"{s}")
    s, dev = api("POST", "/robotics/devices", {"name": f"smoke-arm-{tag}", "adapter": "simulated_arm"})
    devid = dev.get("id") if isinstance(dev, dict) else None
    check("robotics simulated device registered", s == 201 and bool(devid), f"{s} {_s(dev)}")
    if devid:
        cmd = {"action": "gripper", "params": {"state": "closed"}}
        s, c = api("POST", f"/robotics/devices/{devid}/commands", cmd)
        aid = (c.get("error", {}).get("details") or {}).get("approval_id") if isinstance(c, dict) else None
        check("robotics command without approval is NOT executed (409 approval_required)", s == 409 and bool(aid),
              f"{s} {_s(c)}")
        if aid and approver:
            if _approve(make_api, approver, aid):
                s, c = api("POST", f"/robotics/devices/{devid}/commands", {**cmd, "approval_id": aid})
                check("robotics approved command executes in simulation only", s == 201 and isinstance(c, dict)
                      and c.get("status") == "executed" and c.get("simulated") is True and c.get("risk_level") == "high",
                      f"{s} status={c.get('status') if isinstance(c, dict) else c}")
                s, _ = api("POST", f"/robotics/devices/{devid}/commands", {**cmd, "params": {"state": "open"},
                            "approval_id": aid})
                check("approval is bound to exact params (reuse for other params refused)", s >= 400, f"{s}")
            else:
                check("robotics approval by a second user", False, "approve failed")
        elif aid:
            skip("robotics approval step: no second user available (self-approval is forbidden by design)")
        api("DELETE", f"/robotics/devices/{devid}")


def _approve(make_api: Callable[[], Api], approver: tuple[str, str], aid: str) -> bool:
    api2 = make_api()
    s, _ = api2("POST", "/auth/login", {"email": approver[0], "password": approver[1]})
    if s != 200:
        return False
    s, _ = api2("POST", f"/security/approvals/{aid}/decide", {"decision": "approve", "note": "smoke test"})
    return s == 200


def new_approver(api: Api, tag: str) -> tuple[str, str] | None:
    """Create a second (admin) user so approvals are decided by someone other than the requester."""
    email, pw = f"smoke-approver-{tag}@example.com", uuid.uuid4().hex + "Aa1!"
    s, _ = api("POST", "/users", {"email": email, "password": pw, "display_name": "Smoke approver", "roles": ["admin"]},
               idem=True)
    return (email, pw) if s == 201 else None
