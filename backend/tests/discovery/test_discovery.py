"""discovery tests. Local stubs only: stub literature source, stub experiments backend, stub simulation engine.
Nothing here reaches a network, a real model, or the real experiments/sim_core modules."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from aurora import registry
from aurora.contracts.common import AuthContext
from aurora.contracts.discovery import DiscoveryCreate
from aurora.contracts.intelligence import ExecutionContext
from aurora.contracts.research_sources import SourceName, SourceRecord, SourceStatus
from aurora.contracts.tasks import TaskContext
from aurora.db import session_scope
from aurora.discovery import service as svc
from aurora.discovery import task_kinds
from aurora.discovery.seams import SERVICE_DISCOVERY_EXPERIMENTS
from aurora.research_lab import service as research

B = "/api/v1/discovery/projects"


def rec(ext: str, title: str, abstract: str) -> SourceRecord:
    return SourceRecord(source=SourceName.arxiv, external_id=ext, title=title, authors=["A. Author"], abstract=abstract,
                        published_date=date(2024, 1, 2), url="https://arxiv.org/abs/" + ext,
                        attribution="stub attribution", retrieved_at=datetime.now(UTC))


class StubSource:
    def __init__(self, records: list[SourceRecord], status: SourceStatus = SourceStatus.ok) -> None:
        self.records, self.status = records, status

    def search(self, query: str, *, limit: int = 10, **_: Any) -> Any:
        return SimpleNamespace(records=self.records[:limit], status=self.status, detail="")


class StubExperiments:
    """Local stub of the experiments backend: returns scripted run results (this is NOT the real module)."""

    def __init__(self, results: dict[str, Any] | None = None, state: str = "succeeded", simulated: bool = False) -> None:
        self.results, self.state, self.simulated = results or {}, state, simulated
        self.created: list[Any] = []
        self.completed: list[Any] = []

    def create(self, db: Any, ctx: Any, body: Any) -> Any:
        e = SimpleNamespace(id=uuid.uuid4(), body=body)
        self.created.append(e)
        return e

    def run(self, db: Any, ctx: Any, experiment_id: Any, seed: int) -> Any:
        return SimpleNamespace(id=uuid.uuid4(), state=self.state, results=self.results, simulated=self.simulated,
                               error=None if self.state == "succeeded" else "boom")

    def complete(self, db: Any, ctx: Any, experiment_id: Any, body: Any) -> Any:
        self.completed.append(body)
        return SimpleNamespace(id=experiment_id)


class StubSim:
    def run_scenario(self, db: Any, ctx: Any, scenario_id: Any, *, seed: int = 0, overrides: Any = None) -> Any:
        return SimpleNamespace(id=uuid.uuid4(), state="succeeded", summary={"range_m": 12.5}, error=None)


@pytest.fixture(autouse=True)
def clean_registry() -> Iterator[None]:
    # tasks adopts KINDS via discover_task_kinds (task_wiring); register the spec here when that is not wired yet.
    from aurora.tasks import kinds as tk

    added = tk.get_kind("discovery.run") is None
    if added:
        k = task_kinds.KINDS[0]
        tk.register_task_kind(tk.TaskKind(kind=k.kind, handler=k.handler, description=k.description,
                                          input_schema=k.input_schema, risk_level=k.risk_level,
                                          maturity=k.maturity, input_model=k.input_model))
    yield
    if added:
        tk.unregister_task_kind("discovery.run")
    registry.unregister_plugin("research_source", "arxiv")
    registry.unregister_service(SERVICE_DISCOVERY_EXPERIMENTS)
    registry.unregister_service("simulation_engine")


@pytest.fixture
def papers() -> StubSource:
    s = StubSource([rec("1", "Sparse attention methods", "sparse attention reduces memory. More text."),
                    rec("2", "Dense attention study", "dense attention uses memory heavily")])
    registry.register_plugin("research_source", "arxiv", s)
    return s


@pytest.fixture
def reviewer(make_ctx) -> AuthContext:  # noqa: ANN001
    return make_ctx(["owner"], email="reviewer@example.test")


@pytest.fixture
def web(authed_client, app):  # noqa: ANN001, ANN201
    app.state.workflow_engine = None  # tasks stay queued; tests drive stages directly
    return authed_client


def start(web, **kw: Any) -> dict[str, Any]:  # noqa: ANN001
    body = {"domain": "ml systems", "question": "Does sparse attention reduce latency on long sequences?", **kw}
    r = web.post(B, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def drive(db, ctx: AuthContext, did: str) -> str:  # noqa: ANN001
    db.info["tenant_id"] = ctx.tenant_id
    out = "continue"
    for _ in range(20):
        out = svc.run_next_stage(db, ctx, uuid.UUID(did))
        db.commit()
        if out != "continue":
            break
    return out


def approve(web, as_user, reviewer, owner, did: str, stage: str, decision: str = "approve"):  # noqa: ANN001, ANN201
    as_user(reviewer)
    r = web.post(f"{B}/{did}/gates/{stage}/decide", json={"decision": decision, "note": "ok"})
    as_user(owner)
    return r


def test_module_loaded_and_kind(web, app) -> None:  # noqa: ANN001
    rows = [m for m in app.state.module_status if "discovery" in str(m)]
    assert rows and "loaded" in str(rows[0]), rows
    assert task_kinds.KINDS[0].kind == "discovery.run"
    d = start(web)
    assert d["status"] == "queued" and d["task_id"] and d["review_gates"] == ["hypotheses", "design", "report"]
    assert len(web.get(f"{B}/{d['id']}/stages").json()) == 13


def test_full_lifecycle_with_evidence(web, db, as_user, owner_ctx, reviewer, papers) -> None:  # noqa: ANN001
    exp = StubExperiments({"latency_ms": 41.0, "baseline_latency_ms": 55.0})
    registry.register_service(SERVICE_DISCOVERY_EXPERIMENTS, exp)
    d = start(web)
    did = d["id"]
    assert drive(db, owner_ctx, did) == "stop"
    assert web.get(f"{B}/{did}").json()["status"] == "waiting_review"
    stages = {s["stage"]: s for s in web.get(f"{B}/{did}/stages").json()}
    assert stages["hypotheses"]["status"] == "awaiting_review"
    assert stages["literature"]["status"] == "done" and len(stages["literature"]["record_refs"]) == 2
    fs = web.get(f"{B}/{did}/findings").json()
    hyp = [f for f in fs if f["kind"] == "aurora_hypothesis"]
    assert hyp and all(f["evidence"] == [] and f["verification"] == "hypothesis" for f in hyp)
    assert all(f["evidence"] and f["verification"] == "published" for f in fs if f["kind"] == "published_claim")
    # human gate: creator cannot self-approve; reviewer can
    assert web.post(f"{B}/{did}/gates/hypotheses/decide", json={"decision": "approve"}).status_code == 403
    assert approve(web, as_user, reviewer, owner_ctx, did, "hypotheses").status_code == 200
    assert drive(db, owner_ctx, did) == "stop"  # design gate
    assert exp.created and exp.created[0].body.executor == "manual"  # no scenario/executor chosen: honest default
    for gate in ("design", "report"):
        assert approve(web, as_user, reviewer, owner_ctx, did, gate).status_code == 200
        drive(db, owner_ctx, did)
    final = web.get(f"{B}/{did}").json()
    # manual executor produces no results automatically: inconclusive, no fabricated measurement
    assert final["status"] == "concluded_inconclusive"
    assert not [f for f in web.get(f"{B}/{did}/findings").json() if f["kind"] == "measured_result"]
    assert final["report_id"] and final["project_id"]


def test_measured_result_with_executor(web, db, as_user, owner_ctx, reviewer, papers) -> None:  # noqa: ANN001
    exp = StubExperiments({"latency_ms": 41.0, "baseline_latency_ms": 55.0}, simulated=True)
    registry.register_service(SERVICE_DISCOVERY_EXPERIMENTS, exp)
    d = start(web, experiment_executor="benchmark")
    did = d["id"]
    drive(db, owner_ctx, did)
    for gate in ("hypotheses", "design", "report"):
        assert approve(web, as_user, reviewer, owner_ctx, did, gate).status_code == 200
        drive(db, owner_ctx, did)
    final = web.get(f"{B}/{did}").json()
    assert final["status"] == "concluded_with_evidence"
    assert "experiment executor output is simulated" in final["simulated_components"]
    measured = [f for f in web.get(f"{B}/{did}/findings").json() if f["kind"] == "measured_result"]
    assert len(measured) == 2 and all(f["evidence"] and f["verification"] == "experimental" for f in measured)
    assert all(f["verification"] != "verified" for f in web.get(f"{B}/{did}/findings").json())
    assert exp.completed and "not independently verified" in exp.completed[0].limitations


def test_simulation_is_labelled(web, db, as_user, owner_ctx, reviewer, papers) -> None:  # noqa: ANN001
    registry.register_service(SERVICE_DISCOVERY_EXPERIMENTS, StubExperiments())
    registry.register_service("simulation_engine", StubSim())
    d = start(web, simulation_scenario_id=str(uuid.uuid4()))
    did = d["id"]
    drive(db, owner_ctx, did)
    for gate in ("hypotheses", "design", "report"):
        approve(web, as_user, reviewer, owner_ctx, did, gate)
        drive(db, owner_ctx, did)
    final = web.get(f"{B}/{did}").json()
    assert "simulation" in final["simulated_components"] and len(final["simulation_run_ids"]) == 1
    sim = [f for f in web.get(f"{B}/{did}/findings").json() if f["kind"] == "measured_result"]
    assert sim and sim[0]["statement"].startswith("Simulation (model output, not reality)")
    assert sim[0]["evidence"][0]["kind"] == "simulation_run" and sim[0]["evidence"][0]["simulated"] is True


def test_no_capabilities_is_inconclusive_and_honest(web, db, as_user, owner_ctx, reviewer) -> None:  # noqa: ANN001
    d = start(web)  # no sources, no experiments backend (stubs absent; real module may or may not exist)
    did = d["id"]
    drive(db, owner_ctx, did)
    for gate in ("hypotheses", "design", "report"):
        approve(web, as_user, reviewer, owner_ctx, did, gate)
        drive(db, owner_ctx, did)
    final = web.get(f"{B}/{did}").json()
    assert final["status"] == "concluded_inconclusive"
    stages = {s["stage"]: s for s in web.get(f"{B}/{did}/stages").json()}
    assert stages["literature"]["summary"].startswith("unavailable")
    assert not [f for f in web.get(f"{B}/{did}/findings").json() if f["kind"] in ("measured_result", "published_claim")]


def test_reject_gate_concludes_inconclusive(web, db, as_user, owner_ctx, reviewer, papers) -> None:  # noqa: ANN001
    did = start(web)["id"]
    drive(db, owner_ctx, did)
    r = approve(web, as_user, reviewer, owner_ctx, did, "hypotheses", "reject")
    assert r.status_code == 200 and r.json()["status"] == "concluded_inconclusive"
    assert "no discovery is claimed" in r.json()["conclusion"]
    # nothing further runs, and a decided gate cannot be decided again
    assert drive(db, owner_ctx, did) == "stop"
    assert approve(web, as_user, reviewer, owner_ctx, did, "hypotheses").status_code == 409


def test_gate_validation(web, db, as_user, owner_ctx, reviewer, papers) -> None:  # noqa: ANN001
    did = start(web)["id"]
    assert approve(web, as_user, reviewer, owner_ctx, did, "bogus").status_code == 422
    assert approve(web, as_user, reviewer, owner_ctx, did, "design").status_code == 409  # not awaiting review
    assert web.post(f"{B}/{did}/gates/design/decide", json={"decision": "maybe"}).status_code == 422


def test_measured_result_requires_evidence(web, db, owner_ctx) -> None:  # noqa: ANN001
    did = start(web)["id"]
    db.info["tenant_id"] = owner_ctx.tenant_id
    p = svc.get_project(db, owner_ctx, uuid.UUID(did))
    with pytest.raises(ValueError):
        svc.add_finding(db, p, "x", "measured_result", "experimental", [])
    with pytest.raises(ValueError):
        svc.add_finding(db, p, "x", "published_claim", "verified", [{"kind": "paper", "ref": "1"}])


def test_failed_run_is_not_evidence(web, db, as_user, owner_ctx, reviewer, papers) -> None:  # noqa: ANN001
    registry.register_service(SERVICE_DISCOVERY_EXPERIMENTS, StubExperiments({"x": 1.0}, state="failed"))
    did = start(web, experiment_executor="benchmark")["id"]
    drive(db, owner_ctx, did)
    for gate in ("hypotheses", "design", "report"):
        approve(web, as_user, reviewer, owner_ctx, did, gate)
        drive(db, owner_ctx, did)
    assert web.get(f"{B}/{did}").json()["status"] == "concluded_inconclusive"


def test_cancel_and_list(web, db, owner_ctx) -> None:  # noqa: ANN001
    did = start(web)["id"]
    r = web.post(f"{B}/{did}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert web.post(f"{B}/{did}/cancel").status_code == 409
    assert drive(db, owner_ctx, did) == "stop"
    assert web.get(f"{B}?status=cancelled").json()["items"][0]["id"] == did
    assert web.get(f"{B}?status=queued").json()["items"] == []


def test_rbac_and_tenant_isolation(web, as_user, make_ctx, owner_ctx, tenant_b) -> None:  # noqa: ANN001
    did = start(web)["id"]
    as_user(make_ctx(["viewer"]))
    assert web.get(f"{B}/{did}").status_code in (200, 403)
    assert web.post(B, json={"domain": "d", "question": "a question here"}).status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert web.get(f"{B}/{did}").status_code == 404
    assert web.get(f"{B}/{did}/findings").status_code == 404
    assert web.post(f"{B}/{did}/cancel").status_code == 404
    assert web.get(B).json()["items"] == []
    as_user(None)
    assert web.get(B).status_code in (401, 403)


def test_mutations_are_audited(web, db, owner_ctx) -> None:  # noqa: ANN001
    from aurora.audit import service as audit

    did = start(web)["id"]
    web.post(f"{B}/{did}/cancel")
    db.info["tenant_id"] = owner_ctx.tenant_id
    page = audit.query_events(db, owner_ctx.tenant_id, limit=200)
    rows = page[0] if isinstance(page, tuple) else page
    actions = {r.action for r in rows}
    assert {"discovery.project.create", "discovery.project.cancel"} <= actions


def test_task_handler_runs_until_gate(web, db, app, session_factory, owner_ctx, papers) -> None:  # noqa: ANN001
    did = start(web)["id"]

    class Emit:
        task_id = uuid.uuid4()

        def progress(self, *a: Any, **k: Any) -> None: ...
        def log(self, *a: Any, **k: Any) -> None: ...
        def step(self, *a: Any, **k: Any) -> None: ...
        def checkpoint(self, *a: Any, **k: Any) -> None: ...

        @contextmanager
        def session(self) -> Iterator[Any]:
            with session_scope(session_factory, tenant_id=owner_ctx.tenant_id) as s:
                yield s

    out = task_kinds.handle(ExecutionContext(owner_ctx), TaskContext(task_id=uuid.uuid4(), attempt=1),
                            {"discovery_id": did}, Emit())
    assert out["status"] == "waiting_review" and out["stage"] == "hypotheses"
    assert "hypothesis generator: rule-based template (not an LLM)" in out["simulated_components"]
    with pytest.raises(ValueError):  # strict input model rejects extra keys
        task_kinds.DiscoveryRunIn.model_validate({"discovery_id": did, "x": 1})


def test_research_project_hypotheses_labelled(web, db, owner_ctx, papers) -> None:  # noqa: ANN001
    did = start(web)["id"]
    drive(db, owner_ctx, did)
    pid = uuid.UUID(web.get(f"{B}/{did}").json()["project_id"])
    hs = research.list_hypotheses(db, owner_ctx, pid, status=None, origin=None)
    assert hs and all(h.origin == "aurora_generated" and h.status == "hypothesis" and h.evidence == [] for h in hs)


def test_create_schema_unused() -> None:
    assert DiscoveryCreate(domain="d", question="abc").max_papers == 10
