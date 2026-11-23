"""research_lab API tests: local stubs only (stub source adapters, stub review queue). No network."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from aurora import registry
from aurora.contracts.research_sources import SourceName, SourceRecord, SourceStatus

B = "/api/v1/research"


class StubSource:
    def __init__(self, records: dict[str, SourceRecord]) -> None:
        self.records = records
        self.limiter = SimpleNamespace(interval=1.0)

    def search(self, query: str, *, limit: int = 10, year_from=None, year_to=None):  # noqa: ANN001, ANN201
        if not self.records:
            return SimpleNamespace(records=[], status=SourceStatus.offline, detail="stub offline")
        return SimpleNamespace(records=list(self.records.values())[:limit], status=SourceStatus.ok, detail="")

    def get_with_status(self, ext: str):  # noqa: ANN201
        r = self.records.get(ext)
        return (r, SourceStatus.ok, "") if r else (None, SourceStatus.offline, "stub offline")


def rec(ext: str, title: str, abstract: str = "") -> SourceRecord:
    return SourceRecord(source=SourceName.arxiv, external_id=ext, title=title, authors=["A. Author"], abstract=abstract,
                        published_date=date(2024, 1, 2), url="https://arxiv.org/abs/" + ext,
                        attribution="stub attribution", retrieved_at=datetime.now(UTC))


@pytest.fixture
def c(authed_client, app):  # noqa: ANN001, ANN201
    app.state.research_sources = {"arxiv": StubSource({
        "1": rec("1", "Sparse attention methods", "sparse attention reduces memory for transformers"),
        "2": rec("2", "Dense attention study", "dense attention uses memory for transformers heavily")}),
        # every adapter is stubbed so no test can reach the network
        "crossref": StubSource({}), "openalex": StubSource({}), "pubmed": StubSource({})}
    return authed_client


def project(c) -> str:  # noqa: ANN001
    r = c.post(f"{B}/projects", json={"title": "P", "objective": "obj", "tags": ["x"]})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def paper(c, pid: str, **kw: Any) -> dict:  # noqa: ANN001
    r = c.post(f"{B}/projects/{pid}/papers", json={"title": "T", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_module_loaded(client, app) -> None:  # noqa: ANN001
    rows = [m for m in app.state.module_status if "research_lab" in str(m)]
    assert rows and "loaded" in str(rows[0]), rows


def test_project_crud_and_counts(c) -> None:  # noqa: ANN001
    pid = project(c)
    paper(c, pid)
    c.post(f"{B}/projects/{pid}/notes", json={"body": "n"})
    p = c.get(f"{B}/projects/{pid}").json()
    assert p["paper_count"] == 1 and p["note_count"] == 1 and p["status"] == "active"
    assert c.patch(f"{B}/projects/{pid}", json={"status": "archived", "title": "Q"}).json()["status"] == "archived"
    assert c.get(f"{B}/projects?status=active").json()["items"] == []
    assert len(c.get(f"{B}/projects?q=q").json()["items"]) == 1
    assert c.get(f"{B}/projects/{uuid.uuid4()}").status_code == 404


def test_manual_paper_stays_empty_and_labelled_published(c) -> None:  # noqa: ANN001
    pid = project(c)
    p = paper(c, pid)
    assert p["abstract"] == "" and p["doi"] is None and p["retrieved_at"] is None
    assert p["verification"] == "published" and "manual" in p["attribution"]


def test_import_refetches_server_side(c) -> None:  # noqa: ANN001
    pid = project(c)
    r = c.post(f"{B}/projects/{pid}/papers/import", json={"items": [["arxiv", "1"]]})
    assert r.status_code == 201, r.text
    assert r.json()[0]["title"] == "Sparse attention methods" and r.json()[0]["attribution"] == "stub attribution"
    again = c.post(f"{B}/projects/{pid}/papers/import", json={"items": [["arxiv", "1"]]}).json()
    assert again[0]["id"] == r.json()[0]["id"]
    assert c.get(f"{B}/projects/{pid}/papers").json()["items"].__len__() == 1


def test_import_failure_is_atomic_and_honest(c) -> None:  # noqa: ANN001
    pid = project(c)
    r = c.post(f"{B}/projects/{pid}/papers/import", json={"items": [["arxiv", "1"], ["arxiv", "zzz"], ["pubmed", "9"]]})
    assert r.status_code == 503
    fails = r.json()["error"]["details"]["failures"]
    assert {f["external_id"] for f in fails} == {"zzz", "9"}
    assert c.get(f"{B}/projects/{pid}/papers").json()["items"] == []


def test_search_preview_not_stored_and_reports_errors(c) -> None:  # noqa: ANN001
    pid = project(c)
    r = c.post(f"{B}/projects/{pid}/papers/search-preview", json={"query": "attention", "sources": ["arxiv", "pubmed"]})
    assert r.status_code == 200
    assert len(r.json()["records"]) == 2 and r.json()["errors"][0]["source"] == "pubmed"
    assert c.get(f"{B}/projects/{pid}/papers").json()["items"] == []


def test_citations_validation(c) -> None:  # noqa: ANN001
    pid, pid2 = project(c), project(c)
    a, b, other = paper(c, pid, title="A"), paper(c, pid, title="B"), paper(c, pid2, title="O")
    ok = c.post(f"{B}/projects/{pid}/citations", json={"citing_paper_id": a["id"], "cited_paper_id": b["id"]})
    assert ok.status_code == 201
    assert c.post(f"{B}/projects/{pid}/citations", json={"citing_paper_id": a["id"], "cited_paper_id": b["id"]}).status_code == 409
    assert c.post(f"{B}/projects/{pid}/citations", json={"citing_paper_id": a["id"], "cited_paper_id": other["id"]}).status_code == 404
    assert c.post(f"{B}/projects/{pid}/citations", json={"citing_paper_id": a["id"], "cited_paper_id": a["id"]}).status_code == 422
    assert len(c.get(f"{B}/projects/{pid}/citations").json()) == 1
    assert c.delete(f"{B}/papers/{b['id']}").status_code == 204
    assert c.get(f"{B}/projects/{pid}/citations").json() == []


def test_notes_crud(c) -> None:  # noqa: ANN001
    pid = project(c)
    n = c.post(f"{B}/projects/{pid}/notes", json={"body": "one"}).json()
    assert c.patch(f"{B}/notes/{n['id']}", json={"body": "two"}).json()["body"] == "two"
    assert c.post(f"{B}/projects/{pid}/notes", json={"body": "x", "paper_id": str(uuid.uuid4())}).status_code == 404
    assert c.delete(f"{B}/notes/{n['id']}").status_code == 204
    assert c.get(f"{B}/projects/{pid}/notes").json() == []


def test_compare_rule_based(c) -> None:  # noqa: ANN001
    pid = project(c)
    ids = [p["id"] for p in c.post(f"{B}/projects/{pid}/papers/import", json={"items": [["arxiv", "1"], ["arxiv", "2"]]}).json()]
    r = c.post(f"{B}/projects/{pid}/compare", json={"paper_ids": ids})
    assert r.status_code == 200, r.text
    d = r.json()
    rows = {x["field"]: x for x in d["rows"]}
    assert rows["title"]["agree"] is False and rows["published_date"]["agree"] is True
    assert rows["doi"]["agree"] is None  # missing on both: not comparable, not "agree"
    assert "memory" in d["shared_terms"] and "attention" in d["shared_terms"]
    assert any("Rule-based" in n for n in d["notes"])
    bare = paper(c, pid, title="No abstract")
    d2 = c.post(f"{B}/projects/{pid}/compare", json={"paper_ids": [ids[0], bare["id"]]}).json()
    assert d2["shared_terms"] == [] and any("no stored abstract" in n for n in d2["notes"])


def test_hypothesis_origin_rules(c) -> None:  # noqa: ANN001
    pid = project(c)
    pp = paper(c, pid)
    h = f"{B}/projects/{pid}/hypotheses"
    assert c.post(h, json={"statement": "claim", "origin": "published"}).status_code == 422
    pub = c.post(h, json={"statement": "claim", "origin": "published", "source_paper_id": pp["id"]}).json()
    assert pub["status"] == "published" and pub["origin"] == "published"
    assert c.post(h, json={"statement": "gen one", "origin": "aurora_generated"}).status_code == 422
    gen = c.post(h, json={"statement": "gen one", "origin": "aurora_generated", "generated_by_agent": "researcher"}).json()
    assert gen["status"] == "hypothesis" and gen["origin"] == "aurora_generated"
    assert c.post(h, json={"statement": "mine", "generated_by_agent": "x"}).status_code == 422
    assert len(c.get(h).json()) == 2
    assert [x["id"] for x in c.get(h + "?origin=aurora_generated").json()] == [gen["id"]]
    assert [x["id"] for x in c.get(h + "?status=published").json()] == [pub["id"]]
    assert c.delete(f"{B}/papers/{pp['id']}").status_code == 409


def test_verified_needs_resolved_evidence_and_distinct_human(c, owner_ctx, as_user, make_ctx, db, tenant_a) -> None:  # noqa: ANN001
    from aurora.collab.models import CollabReviewItem
    from aurora.experiments.models import Experiment, ExperimentRun
    pid = project(c)
    h = c.post(f"{B}/projects/{pid}/hypotheses", json={"statement": "gen", "origin": "aurora_generated",
                                                       "generated_by_agent": "a"}).json()
    url = f"{B}/hypotheses/{h['id']}/status"
    reviewer = make_ctx(["owner"])
    svc_ctx = reviewer.model_copy(update={"is_service": True})
    good_ref = {"status": "verified", "evidence": [{"kind": "experiment", "ref": str(uuid.uuid4())}]}
    # creator may not verify their own hypothesis, even with any evidence
    assert c.post(url, json=good_ref).status_code == 403
    as_user(svc_ctx)
    assert c.post(url, json=good_ref).status_code == 403
    as_user(make_ctx(["viewer"]))
    assert c.post(url, json=good_ref).status_code == 403  # no reviewer permission (or no research write)
    as_user(reviewer)
    assert c.post(url, json={"status": "verified"}).status_code == 422
    assert c.post(url, json={"status": "verified", "evidence": [{"kind": "paper", "ref": "p1"}]}).status_code == 422
    assert c.post(url, json={"status": "verified", "evidence": [{"kind": "simulation", "ref": "x"}]}).status_code == 422
    assert c.post(url, json={"status": "verified", "evidence": [{"kind": "experiment", "ref": "made-up"}]}).status_code == 422
    assert c.post(url, json=good_ref).status_code == 422  # well-formed but no such experiment
    assert c.post(url, json={"status": "published"}).status_code == 422  # generated cannot become 'published'
    assert c.post(url, json={"status": "experimental"}).status_code == 422
    exp = Experiment(tenant_id=tenant_a, title="e", question="q", hypothesis="h", project_id=uuid.UUID(pid),
                     status="running", created_by=owner_ctx.user_id)
    exp.id = uuid.uuid4()
    db.add(exp)
    db.flush()
    run = ExperimentRun(tenant_id=tenant_a, experiment_id=exp.id, state="succeeded", simulated=True)
    db.add(run)
    db.commit()
    ev = {"status": "verified", "evidence": [{"kind": "experiment", "ref": f"experiment:{exp.id}"}]}
    assert c.post(url, json=ev).status_code == 422  # only a simulated run: a model, not verification
    run.simulated = False
    db.commit()
    r = c.post(url, json=ev)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "verified" and r.json()["reviewed_by"] == str(reviewer.user_id)
    assert [x["to"] for x in r.json()["status_history"]] == ["hypothesis", "verified"]
    back = c.post(url, json={"status": "unresolved", "note": "conflicting replication"}).json()
    assert back["status"] == "unresolved" and back["reviewed_by"] is None and len(back["evidence"]) == 1
    # review-item evidence must be an ACCEPTED item for this project resolved by someone other than the creator
    item = CollabReviewItem(tenant_id=tenant_a, kind="research_findings", status="accepted", title="t",
                            ref_module="research_lab", ref_id=pid, resolved_by=reviewer.user_id)
    db.add(item)
    db.commit()
    rv = {"status": "verified", "evidence": [{"kind": "review", "ref": str(item.id)}]}
    assert c.post(url, json=rv).status_code == 200


def test_manual_paper_cannot_pose_as_fetched_or_displace_import(c) -> None:  # noqa: ANN001
    pid = project(c)
    p = paper(c, pid, title="FAKE", doi="10.9999/fake.1", source="arxiv", external_id="1", license="cc-by-4.0")
    assert p["source"] is None and p["external_id"] is None and p["license"] is None and p["retrieved_at"] is None
    assert "unverified" in p["attribution"]
    imp = c.post(f"{B}/projects/{pid}/papers/import", json={"items": [["arxiv", "1"]]})
    assert imp.status_code == 201, imp.text
    got = imp.json()[0]
    assert got["id"] != p["id"] and got["retrieved_at"] is not None and got["title"] == "Sparse attention methods"


def test_review_request_unavailable_then_stub(c) -> None:  # noqa: ANN001
    pid = project(c)
    r = c.post(f"{B}/projects/{pid}/review-request")
    if r.status_code == 503:  # collab service not loaded: honest unavailable
        assert r.json()["error"]["code"] == "unavailable"
    calls: list[dict] = []
    item = uuid.uuid4()

    class Q:
        def enqueue(self, db, ctx, **kw):  # noqa: ANN001, ANN201
            calls.append(kw)
            return SimpleNamespace(id=item, status="pending")

    registry.register_service("review_enqueuer", Q())
    try:
        r = c.post(f"{B}/projects/{pid}/review-request")
        assert r.status_code == 201, r.text
        assert r.json() == {"review_item_id": str(item), "status": "pending"}
        assert calls[0]["ref_id"] == uuid.UUID(pid) and "papers" in calls[0]["detail"]
    finally:
        registry.unregister_service("review_enqueuer")


def test_rbac(c, make_ctx, as_user) -> None:  # noqa: ANN001
    pid = project(c)
    viewer = make_ctx(permissions={"research:read"})
    as_user(viewer)
    assert c.get(f"{B}/projects").status_code == 200
    assert c.post(f"{B}/projects", json={"title": "x", "objective": "y"}).status_code == 403
    assert c.post(f"{B}/projects/{pid}/hypotheses", json={"statement": "abc"}).status_code == 403
    assert c.post(f"{B}/projects/{pid}/papers/import", json={"items": [["arxiv", "1"]]}).status_code == 403
    assert c.post(f"{B}/projects/{pid}/review-request").status_code == 403
    assert c.delete(f"{B}/papers/{uuid.uuid4()}").status_code == 403
    as_user(make_ctx(permissions=set()))
    assert c.get(f"{B}/projects").status_code == 403


def test_tenant_isolation(c, make_ctx, as_user, tenant_b) -> None:  # noqa: ANN001
    pid = project(c)
    pp = paper(c, pid)
    n = c.post(f"{B}/projects/{pid}/notes", json={"body": "secret"}).json()
    h = c.post(f"{B}/projects/{pid}/hypotheses", json={"statement": "abc"}).json()
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{B}/projects").json()["items"] == []
    for url in (f"{B}/projects/{pid}", f"{B}/projects/{pid}/papers", f"{B}/projects/{pid}/notes",
                f"{B}/projects/{pid}/hypotheses", f"{B}/projects/{pid}/citations"):
        assert c.get(url).status_code == 404, url
    assert c.patch(f"{B}/notes/{n['id']}", json={"body": "x"}).status_code == 404
    assert c.delete(f"{B}/papers/{pp['id']}").status_code == 404
    assert c.post(f"{B}/hypotheses/{h['id']}/status", json={"status": "unresolved"}).status_code == 404
    assert c.post(f"{B}/projects/{pid}/review-request").status_code == 404


def test_mutations_audited(c, db, tenant_a) -> None:  # noqa: ANN001
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select

    pid = project(c)
    paper(c, pid)
    c.post(f"{B}/projects/{pid}/hypotheses", json={"statement": "abc"})
    actions = {a for (a,) in db.execute(select(AuditEvent.action).where(AuditEvent.tenant_id == tenant_a))}
    assert {"research.project.create", "research.paper.add", "research.hypothesis.create"} <= actions


def test_pagination(c) -> None:  # noqa: ANN001
    for _ in range(3):
        project(c)
    p1 = c.get(f"{B}/projects?limit=2").json()
    assert len(p1["items"]) == 2 and p1["next_cursor"]
    assert len(c.get(f"{B}/projects?limit=2&cursor={p1['next_cursor']}").json()["items"]) == 1
