"""experiment + simulation -> discovery report, through the real task engine, sim_core, experiments, research_lab and
discovery modules. Only the model (not used here) and the literature source transport are stubs: the arXiv adapter is the
REAL adapter over an httpx.MockTransport serving a clearly synthetic Atom feed (no network).

Every number asserted below is recomputed independently in the test (closed-form projectile range) and compared with what
the system stored, so a passing test shows the stored value came from a real computation."""

from __future__ import annotations

import math
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from aurora import registry
from aurora.contracts.common import AuthContext
from aurora.contracts.experiments import CompleteIn, ExperimentCreate
from aurora.contracts.protocols import PLUGIN_EXPERIMENT_EXECUTOR
from aurora.research_sources.arxiv import ArxivSource
from fastapi.testclient import TestClient

from .conftest import poll
from .helpers import API, audit_actions, err_code, ok

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/" xmlns:arxiv="http://arxiv.org/schemas/atom">
<opensearch:totalResults>2</opensearch:totalResults>
<entry><id>http://arxiv.org/abs/2401.00001v1</id><published>2024-01-02T00:00:00Z</published><title>[synthetic fixture] Projectile range models</title><summary>Projectile range depends on launch speed and angle. Drag reduces range. Synthetic test fixture, not a real paper.</summary><author><name>A. Fixture</name></author><arxiv:primary_category term="physics.class-ph"/></entry>
<entry><id>http://arxiv.org/abs/2401.00002v1</id><published>2024-01-03T00:00:00Z</published><title>[synthetic fixture] Ballistics with quadratic drag</title><summary>Quadratic drag lowers range relative to vacuum. Synthetic test fixture, not a real paper.</summary><author><name>B. Fixture</name></author></entry>
</feed>"""
PARAMS = {"speed": 20.0, "angle_deg": 30.0, "drag_coeff": 0.0}
G = 9.81
VACUUM_RANGE = PARAMS["speed"] ** 2 * math.sin(math.radians(2 * PARAMS["angle_deg"])) / G  # independent closed form
ASSUME = "Point mass, uniform gravity, flat ground, no drag or wind (vacuum projectile)."
VALID = "Cross-checked against the closed-form range v^2 sin(2 theta) / g in this test."


class FastArxiv(ArxivSource):
    rate_per_second = 1000.0


@pytest.fixture
def offline_arxiv() -> ArxivSource:
    """Real arXiv adapter, mock transport; registered where discovery/agents look for research sources."""
    src = FastArxiv(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=ATOM.encode())))
    registry.register_plugin("research_source", "arxiv", src)
    return src


class ExperimentsBackend:
    """`discovery_experiments` seam (discovery/seams.py). discovery's default adapter needs create_experiment /
    run_experiment_sync / complete_experiment, which aurora.experiments.service does not have (see
    test_discovery_default_experiments_adapter). This shim creates/completes through the REAL experiments service and
    runs the REAL registered executor inline, persisting a real ExperimentRun row."""

    def create(self, db: Any, ctx: Any, body: ExperimentCreate) -> Any:
        from aurora.experiments import service

        return service.create(db, ctx, body)

    def run(self, db: Any, ctx: Any, experiment_id: uuid.UUID, seed: int) -> Any:
        from aurora.experiments import service
        from aurora.experiments.executors import repro_info
        from aurora.experiments.models import Experiment, ExperimentRun

        e = db.get(Experiment, experiment_id)
        cfg = {**(e.config or {}), "domain": "physics.projectile", "params": PARAMS}
        out = registry.get_plugin(PLUGIN_EXPERIMENT_EXECUTOR, e.executor)({"id": str(e.id)}, cfg, seed, lambda: None)
        run = ExperimentRun(tenant_id=ctx.tenant_id, experiment_id=e.id, state="succeeded", seed=seed, config=cfg,
                            results=out["results"], simulated=bool(out.get("simulated")),
                            repro=repro_info(seed, cfg, None, out.get("code_ref")))
        db.add(run)
        db.flush()
        service.refresh_status(db, e)
        return run

    def complete(self, db: Any, ctx: Any, experiment_id: uuid.UUID, body: CompleteIn) -> Any:
        from aurora.experiments import service

        return service.complete(db, ctx, experiment_id, body)


# ------------------------------------------------------------------------------------------------- simulation
def make_scenario(c: TestClient, **over: Any) -> dict[str, Any]:
    body = {"name": "projectile 30deg", "domain": "physics.projectile", "parameters": dict(PARAMS), "assumptions": ASSUME,
            "validation_notes": VALID, **over}
    return ok(c.post(f"{API}/simulation/scenarios", json=body))


def test_simulation_matches_closed_form_and_is_reproducible(authed_client: TestClient) -> None:
    c = authed_client
    status = ok(c.get(f"{API}/simulation/status"))
    assert status["mode"] == "simulation" and status["external_engines"]["mujoco"] == "unavailable"  # no fake MuJoCo/Isaac
    domains = {d["name"]: d for d in ok(c.get(f"{API}/simulation/domains"))}
    assert domains["physics.projectile"]["assumptions"] and domains["physics.projectile"]["analytic_checks"]
    assert domains["physics.mujoco"]["availability"] == "unavailable" if "physics.mujoco" in domains else True
    sc = make_scenario(c)
    a = ok(c.post(f"{API}/simulation/scenarios/{sc['id']}/runs", json={"seed": 7}))
    b = ok(c.post(f"{API}/simulation/scenarios/{sc['id']}/runs", json={"seed": 7}))
    assert a["mode"] == "simulation" and a["state"] == "succeeded" and a["assumptions"] == ASSUME  # run keeps its own copy
    assert a["summary"]["range"] == pytest.approx(VACUUM_RANGE, rel=1e-6)  # independent closed-form check
    assert a["summary"]["range"] == b["summary"]["range"] and a["summary"]["max_height"] == b["summary"]["max_height"]  # seeded: identical
    drag = ok(c.post(f"{API}/simulation/scenarios/{sc['id']}/runs", json={"seed": 7, "overrides": {"drag_coeff": 0.05}}))
    assert drag["summary"]["range"] < a["summary"]["range"]  # physics: drag shortens range
    cmp = ok(c.post(f"{API}/simulation/runs/compare", json={"run_ids": [a["id"], drag["id"]]}))
    assert cmp["same_scenario"] and any(r["key"] == "range" and r["spread"] > 0 for r in cmp["rows"])
    csv = c.get(f"{API}/simulation/runs/{a['id']}/export", params={"format": "csv"})
    assert csv.status_code == 200 and "t" in csv.text.splitlines()[0]


def test_scenario_without_assumptions_or_with_bad_parameters_is_refused(authed_client: TestClient) -> None:
    c = authed_client
    base = {"name": "x", "domain": "physics.projectile", "parameters": {}, "assumptions": ASSUME, "validation_notes": VALID}
    assert c.post(f"{API}/simulation/scenarios", json={**base, "assumptions": "too short"}).status_code == 422
    assert c.post(f"{API}/simulation/scenarios", json={**base, "parameters": {"angle_deg": 500}}).status_code in (400, 422)
    assert c.post(f"{API}/simulation/scenarios", json={**base, "domain": "magic.unobtainium"}).status_code in (400, 404, 422)
    mj = c.post(f"{API}/simulation/scenarios", json={**base, "domain": "robotics.mujoco"})
    assert mj.status_code in (400, 404, 422, 503)


# ------------------------------------------------------------------------------------------------- experiments
def test_experiment_run_reproduce_complete_flow(authed_client: TestClient, wait_task: Callable[..., dict[str, Any]]) -> None:
    c = authed_client
    exp = ok(c.post(f"{API}/experiments", json={
        "title": "range vs closed form", "question": "Does the simulated range match v^2 sin(2t)/g?",
        "hypothesis": "They agree to 1e-6 relative", "executor": "simulation", "metrics": ["range"],
        "config": {"domain": "physics.projectile", "params": PARAMS}}))
    run = ok(c.post(f"{API}/experiments/{exp['id']}/runs", json={"seed": 3}))
    assert run["results"] == {} and run["state"] == "queued"  # nothing recorded before a real computation
    assert wait_task(run["task_id"])["status"] == "succeeded"
    done = ok(c.get(f"{API}/experiments/runs/{run['id']}"))
    assert done["state"] == "succeeded" and done["simulated"] is True
    assert done["results"]["summary"]["range"] == pytest.approx(VACUUM_RANGE, rel=1e-6)
    assert done["repro"]["seed"] == 3 and len(done["repro"]["env_hash"]) == 64 and done["repro"]["config_hash"]
    # completing needs limitations and succeeded runs; afterwards the record is immutable
    assert c.post(f"{API}/experiments/{exp['id']}/complete", json={
        "conclusion": "ok", "limitations": "l", "based_on_run_ids": [str(uuid.uuid4())]}).status_code == 422
    rep = ok(c.post(f"{API}/experiments/{exp['id']}/reproduce"))
    assert wait_task(rep["task_id"])["status"] == "succeeded"
    chk = ok(c.get(f"{API}/experiments/runs/{rep['new_run_id']}/reproduction"))
    assert chk["reproducible"] is True and chk["same_env_hash"] is True and max(v for v in chk["metric_diffs"].values() if v is not None) == 0.0
    fin = ok(c.post(f"{API}/experiments/{exp['id']}/complete", json={
        "conclusion": "Simulated range equals the closed form within 1e-6.", "limitations": "One scenario, vacuum, simulation only.",
        "based_on_run_ids": [run["id"]]}))
    assert fin["status"] == "completed" and fin["reproducible"] is True
    assert c.patch(f"{API}/experiments/{exp['id']}", json={"title": "changed"}).status_code == 409  # immutable
    assert c.post(f"{API}/experiments/{exp['id']}/runs", json={"seed": 1}).status_code == 409
    prog = ok(c.get(f"{API}/experiments/progress"))
    assert (prog["total"], prog["completed"], prog["reproducible"]) == (1, 1, 1)


def test_manual_experiment_never_gets_invented_results(authed_client: TestClient) -> None:
    c = authed_client
    exp = ok(c.post(f"{API}/experiments", json={"title": "m", "question": "q?", "hypothesis": "h", "executor": "manual"}))
    r = c.post(f"{API}/experiments/{exp['id']}/runs", json={"seed": 1})
    assert r.status_code == 409 and "never recorded without a real computation" in r.json()["error"]["message"]
    r2 = c.post(f"{API}/experiments", json={"title": "u", "question": "q?", "hypothesis": "h", "executor": "gpu-cluster"})
    run = c.post(f"{API}/experiments/{ok(r2)['id']}/runs", json={"seed": 1})
    assert run.status_code == 503 and err_code(run) == "unavailable"  # unregistered executor => unavailable, not faked


# ------------------------------------------------------------------------------------------------- discovery
@pytest.fixture
def reviewer(make_ctx: Callable[..., AuthContext]) -> AuthContext:
    return make_ctx(["owner"], email="reviewer@example.test")


def wait_disc(c: TestClient, did: str, want: set[str], timeout: float = 30.0) -> dict[str, Any]:
    return poll(lambda: ok(c.get(f"{API}/discovery/projects/{did}")), lambda d: d["status"] in want, f"discovery in {want}", timeout)


def drive_discovery(c: TestClient, as_user: Callable[..., None], owner: AuthContext, reviewer: AuthContext, did: str) -> dict[str, Any]:
    """Advance through every human gate the way a reviewer would."""
    gates: list[str] = []
    for _ in range(5):
        d = wait_disc(c, did, {"waiting_review", "concluded_with_evidence", "concluded_inconclusive", "failed", "cancelled"})
        if d["status"] != "waiting_review":
            d["gates_decided"] = gates  # type: ignore[assignment]
            return d
        stage = d["current_stage"]
        assert c.post(f"{API}/discovery/projects/{did}/gates/{stage}/decide", json={"decision": "approve"}).status_code == 403  # creator
        as_user(reviewer)
        ok(c.post(f"{API}/discovery/projects/{did}/gates/{stage}/decide", json={"decision": "approve", "note": "reviewed"}))
        as_user(owner)
        gates.append(stage)
    raise AssertionError("discovery never finished")


def test_discovery_with_experiment_and_simulation_yields_evidence_backed_report(
        authed_client: TestClient, as_user: Callable[..., None], owner_ctx: AuthContext, reviewer: AuthContext,
        offline_arxiv: ArxivSource) -> None:
    c = authed_client
    registry.register_service("discovery_experiments", ExperimentsBackend())
    sc = make_scenario(c)
    d = ok(c.post(f"{API}/discovery/projects", json={
        "domain": "classical mechanics", "question": "Does launch angle 30 degrees give the expected projectile range?",
        "simulation_scenario_id": sc["id"], "experiment_executor": "simulation", "max_papers": 5}))
    assert d["status"] in {"queued", "running"} and d["review_gates"] == ["hypotheses", "design", "report"]
    done = drive_discovery(c, as_user, owner_ctx, reviewer, d["id"])
    assert done["gates_decided"] == ["hypotheses", "design", "report"]
    assert done["status"] == "concluded_with_evidence", done
    assert "simulation" in done["simulated_components"]  # shown to the user: results are from a model
    assert "not independently verified" in done["conclusion"]

    stages = {s["stage"]: s for s in ok(c.get(f"{API}/discovery/projects/{d['id']}/stages"))}
    assert all(stages[s]["status"] == "done" for s in ("literature", "execute", "evaluate", "report", "store"))
    assert len(stages["literature"]["record_refs"]) == 2  # the two papers served by the (offline) adapter
    findings = ok(c.get(f"{API}/discovery/projects/{d['id']}/findings"))
    kinds = {f["kind"] for f in findings}
    assert {"published_claim", "aurora_hypothesis", "measured_result"} <= kinds
    for f in findings:
        if f["kind"] == "aurora_hypothesis":
            assert f["evidence"] == [] and f["verification"] == "hypothesis"  # a hypothesis is never a finding
        if f["kind"] == "published_claim":
            assert f["verification"] == "published" and f["evidence"]
        if f["kind"] == "measured_result":
            assert f["evidence"] and f["verification"] == "experimental" and all(e["simulated"] for e in f["evidence"])
            assert f["verification"] != "verified"
    # evidence links resolve to REAL stored runs whose numbers match the independent closed form
    measured = [f for f in findings if f["kind"] == "measured_result"]
    sim_ref = next(e["ref"] for f in measured for e in f["evidence"] if e["kind"] == "simulation_run")
    assert ok(c.get(f"{API}/simulation/runs/{sim_ref}"))["summary"]["range"] == pytest.approx(VACUUM_RANGE, rel=1e-6)
    exp_ref = stages["execute"]["record_refs"][0].split(":", 1)[1]  # the experiment run is recorded on the execute stage
    exp_run = ok(c.get(f"{API}/experiments/runs/{exp_ref}"))
    assert exp_run["state"] == "succeeded" and exp_run["simulated"] is True
    assert exp_run["results"]["summary"]["range"] == pytest.approx(VACUUM_RANGE, rel=1e-6)
    exp = ok(c.get(f"{API}/experiments/{done['experiment_ids'][-1]}"))
    assert exp["executor"] == "simulation" and exp["project_id"] == done["project_id"]
    notes = ok(c.get(f"{API}/research/projects/{done['project_id']}/notes"))
    assert any("Discovery conclusion" in n["body"] for n in notes)
    hyps = ok(c.get(f"{API}/research/projects/{done['project_id']}/hypotheses"))
    assert hyps and all(h["origin"] == "aurora_generated" and h["status"] != "verified" for h in hyps)  # never self-promoted
    # a research report is built from those stored records only, and its citations resolve
    rep = ok(c.post(f"{API}/research/reports", json={
        "project_id": done["project_id"], "experiment_ids": done["experiment_ids"], "simulation_run_ids": done["simulation_run_ids"]}))
    assert rep["status"] == "generated" and rep["citation_check"]["ok"] and rep["generated_from"]["papers"] == 2
    assert rep["generated_from"]["experiments"] >= 1 and rep["generated_from"]["runs"] >= 1
    assert ok(c.post(f"{API}/research/reports/{rep['id']}/check-citations"))["unknown_citations"] == []
    md = c.get(f"{API}/research/reports/{rep['id']}/export", params={"format": "md"})
    assert md.status_code == 200 and "Not peer reviewed" in md.text and "Verification: published claim, not independently verified" in md.text
    acts = audit_actions(c)
    for a in ("discovery.gate.decide", "discovery.stage.complete", "research.report.create", "research.note.add"):
        assert a in acts, acts


def test_discovery_without_experiments_is_inconclusive_not_a_discovery(
        authed_client: TestClient, as_user: Callable[..., None], owner_ctx: AuthContext, reviewer: AuthContext, offline_arxiv: ArxivSource) -> None:
    c = authed_client
    d = ok(c.post(f"{API}/discovery/projects", json={"domain": "classical mechanics",
                                                     "question": "Is there a new law relating angle and range?"}))
    done = drive_discovery(c, as_user, owner_ctx, reviewer, d["id"])
    assert done["status"] == "concluded_inconclusive" and "No discovery is claimed" in done["conclusion"]
    findings = ok(c.get(f"{API}/discovery/projects/{d['id']}/findings"))
    assert not [f for f in findings if f["kind"] == "measured_result"]  # no run => no measured result invented


def test_discovery_reject_at_gate_concludes_inconclusive(
        authed_client: TestClient, as_user: Callable[..., None], owner_ctx: AuthContext, reviewer: AuthContext, offline_arxiv: ArxivSource) -> None:
    c = authed_client
    d = ok(c.post(f"{API}/discovery/projects", json={"domain": "classical mechanics", "question": "Rejected idea question?"}))
    waiting = wait_disc(c, d["id"], {"waiting_review"})
    as_user(reviewer)
    ok(c.post(f"{API}/discovery/projects/{d['id']}/gates/{waiting['current_stage']}/decide", json={"decision": "reject", "note": "weak"}))
    out = ok(c.get(f"{API}/discovery/projects/{d['id']}"))
    assert out["status"] == "concluded_inconclusive" and "Rejected" in out["conclusion"]


def test_discovery_rbac_and_tenant_isolation(authed_client: TestClient, as_user: Callable[..., None], make_ctx: Callable[..., Any],
                                             tenant_b: uuid.UUID, offline_arxiv: ArxivSource) -> None:
    c = authed_client
    d = ok(c.post(f"{API}/discovery/projects", json={"domain": "x", "question": "Tenant isolation question?"}))
    as_user(make_ctx(permissions={"discovery:read"}))
    assert c.get(f"{API}/discovery/projects/{d['id']}").status_code == 200
    assert c.post(f"{API}/discovery/projects", json={"domain": "x", "question": "nope nope"}).status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{API}/discovery/projects/{d['id']}").status_code == 404
    assert ok(c.get(f"{API}/discovery/projects"))["items"] == []


def test_discovery_uses_nested_experiment_results(authed_client: TestClient, as_user: Callable[..., None], owner_ctx: AuthContext,
                                                      reviewer: AuthContext, offline_arxiv: ArxivSource) -> None:
    c = authed_client
    registry.register_service("discovery_experiments", ExperimentsBackend())
    sc = make_scenario(c)
    d = ok(c.post(f"{API}/discovery/projects", json={"domain": "classical mechanics", "question": "Nested results question?",
                                                     "simulation_scenario_id": sc["id"], "experiment_executor": "simulation"}))
    done = drive_discovery(c, as_user, owner_ctx, reviewer, d["id"])
    findings = ok(c.get(f"{API}/discovery/projects/{d['id']}/findings"))
    assert any(e["kind"] == "experiment_run" for f in findings for e in f["evidence"])
    assert ok(c.get(f"{API}/experiments/{done['experiment_ids'][-1]}"))["status"] == "completed"


def test_discovery_default_experiments_adapter(authed_client: TestClient, as_user: Callable[..., None], owner_ctx: AuthContext,
                                                   reviewer: AuthContext, offline_arxiv: ArxivSource) -> None:
    c = authed_client
    sc = make_scenario(c)
    d = ok(c.post(f"{API}/discovery/projects", json={"domain": "classical mechanics", "question": "Default adapter question?",
                                                     "simulation_scenario_id": sc["id"], "experiment_executor": "simulation"}))
    done = drive_discovery(c, as_user, owner_ctx, reviewer, d["id"])
    assert done["experiment_ids"], "no experiment was registered: experiments backend unavailable"
    stages = {s["stage"]: s for s in ok(c.get(f"{API}/discovery/projects/{d['id']}/stages"))}
    assert stages["design"]["status"] == "done", stages["design"]["summary"]
