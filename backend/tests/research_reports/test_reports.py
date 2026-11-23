"""research_reports: generation from stored records, citation integrity, export, RBAC, tenant isolation."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import pytest
from aurora import registry
from aurora.research_lab.models import ResearchHypothesis, ResearchNote, ResearchPaper, ResearchProject
from aurora.research_reports.citations import check_citations, extract_citations
from aurora.research_reports.records import SERVICE_NAME

URL = "/api/v1/research/reports"


class _P:
    def __init__(self, id_: uuid.UUID, doi: str | None = None, url: str | None = None, ext: str | None = None):
        self.id, self.doi, self.url, self.external_id = id_, doi, url, ext


def _seed(db, tenant, user=None, *, papers=2, hyps=1, notes=1, objective="Study X"):
    user = user or uuid.uuid4()
    p = ResearchProject(tenant_id=tenant, title="Proj", objective=objective, methodology="Meth", created_by=user)
    db.add(p)
    db.flush()
    ps = [ResearchPaper(tenant_id=tenant, project_id=p.id, title=f"Paper {i}", authors=["A", "B"], doi=f"10.1234/abc{i}",
                        venue="J", published_date=date(2020, 1, 1), license="cc-by", source="arxiv",
                        external_id=f"ext{i}", added_by=user) for i in range(papers)]
    db.add_all(ps)
    for i in range(hyps):
        db.add(ResearchHypothesis(tenant_id=tenant, project_id=p.id, statement=f"H{i}", origin="user",
                                  status="hypothesis", created_by=user))
    for i in range(notes):
        db.add(ResearchNote(tenant_id=tenant, project_id=p.id, body=f"note {i}", created_by=user))
    db.commit()
    return p, ps


class Reader:
    def __init__(self, exps=None, sims=None):
        self.exps, self.sims = exps or [], sims or []

    def experiments(self, db, ids):
        return [e for e in self.exps if e["id"] in {str(i) for i in ids}]

    def simulation_runs(self, db, ids):
        return [s for s in self.sims if s["id"] in {str(i) for i in ids}]


@pytest.fixture
def reader():
    r = Reader()
    registry.register_service(SERVICE_NAME, r)
    yield r
    registry.unregister_service(SERVICE_NAME)


def _exp(pid, refs=(), **kw):
    e: dict[str, Any] = {"id": str(uuid.uuid4()), "title": "E", "question": "Q?", "hypothesis": "H", "references": list(refs),
         "baseline": "base", "config": {"lr": 0.1}, "metrics": ["acc"], "executor": "benchmark", "status": "completed",
         "limitations": "small sample", "conclusion": "it worked", "project_id": str(pid), "reproducible": None,
         "runs": [{"id": str(uuid.uuid4()), "state": "succeeded", "seed": 3, "results": {"acc": 0.5}, "simulated": False,
                   "error": None, "repro": None}]}
    e.update(kw)
    return e


def test_unit_citation_extraction():
    pid = uuid.uuid4()
    c, u = extract_citations(f"see [paper:{pid}] and doi 10.1234/ABC0. also [ref:foo] [cite:ext1] [@zzz]")
    assert str(pid) in c and "10.1234/abc0" in c and "ext1" in c and "zzz" in c and u == ["ref:foo"]
    res = check_citations([f"[paper:{pid}] 10.9999/x"], [_P(pid)])
    assert not res.ok and res.unknown_citations == ["10.9999/x"] and res.checked == 2


def test_generate_from_stored_records(authed_client, db, owner_ctx):
    p, ps = _seed(db, owner_ctx.tenant_id)
    r = authed_client.post(URL, json={"project_id": str(p.id)})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["status"] == "generated" and j["citation_check"]["ok"]
    assert j["generated_from"] == {"papers": 2, "hypotheses": 1, "experiments": 0, "runs": 0, "notes": 1}
    secs = {s["key"]: s for s in j["sections"]}
    assert list(secs) == ["objective", "sources", "publication_details", "methodology", "setup", "results", "limitations",
                          "confidence", "unresolved_questions"]
    assert "Study X" in secs["objective"]["markdown"] and f"[paper:{ps[0].id}]" in secs["sources"]["markdown"]
    assert "10.1234/abc0" in secs["publication_details"]["markdown"]
    assert secs["results"]["empty"] and "no stored results" in secs["results"]["markdown"]
    assert secs["limitations"]["empty"] and "H0" in secs["unresolved_questions"]["markdown"]
    assert "No numeric confidence" in secs["confidence"]["markdown"]
    got = authed_client.get(f"{URL}/{j['id']}")
    assert got.status_code == 200 and got.json()["id"] == j["id"]
    lst = authed_client.get(URL, params={"project_id": str(p.id)}).json()
    assert [i["id"] for i in lst["items"]] == [j["id"]]


def test_empty_project_status_empty(authed_client, db, owner_ctx):
    p, _ = _seed(db, owner_ctx.tenant_id, papers=0, hyps=0, notes=0, objective="")
    p.methodology = ""
    db.commit()
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    assert j["status"] == "empty" and all(s["empty"] for s in j["sections"])
    assert authed_client.get(f"{URL}/{j['id']}/export").status_code == 200  # labelled empty, not a failed report


def test_experiments_and_simulation_results(authed_client, db, owner_ctx, reader):
    p, ps = _seed(db, owner_ctx.tenant_id)
    e = _exp(p.id, refs=[str(ps[0].id), "10.1234/ABC1"])
    sim = {"id": str(uuid.uuid4()), "domain": "epi", "state": "succeeded", "seed": 1, "parameters": {"beta": 2},
           "summary": {"peak": 12.5}, "assumptions": "well mixed", "error": None, "mode": "simulation"}
    reader.exps, reader.sims = [e], [sim]
    j = authed_client.post(URL, json={"project_id": str(p.id), "experiment_ids": [e["id"]],
                                      "simulation_run_ids": [sim["id"]], "title": "T"}).json()
    assert j["title"] == "T" and j["status"] == "generated"
    secs = {s["key"]: s["markdown"] for s in j["sections"]}
    assert '"acc": 0.5' in secs["results"] and "peak" in secs["results"] and "SIMULATION" in secs["results"]
    assert "not reality" in secs["results"] and "small sample" in secs["limitations"]
    assert f"[paper:{ps[0].id}]" in secs["methodology"] and f"[paper:{ps[1].id}]" in secs["methodology"]
    assert "well mixed" in secs["setup"]
    assert j["generated_from"]["experiments"] == 1 and j["generated_from"]["runs"] == 2


def test_unknown_experiment_reference_fails_integrity(authed_client, db, owner_ctx, reader):
    p, _ = _seed(db, owner_ctx.tenant_id)
    e = _exp(p.id, refs=["10.9999/fake.paper"])
    reader.exps = [e]
    j = authed_client.post(URL, json={"project_id": str(p.id), "experiment_ids": [e["id"]]}).json()
    assert j["status"] == "integrity_failed" and not j["citation_check"]["ok"]
    assert "ref:10.9999/fake.paper" in j["citation_check"]["unknown_citations"]
    x = authed_client.get(f"{URL}/{j['id']}/export")
    assert x.status_code == 409 and x.json()["error"]["code"] == "integrity_failed"
    assert authed_client.get(f"{URL}/{j['id']}/export", params={"format": "pdf"}).status_code == 409


def test_fabricated_citation_in_stored_text_rejected(authed_client, db, owner_ctx):
    p, _ = _seed(db, owner_ctx.tenant_id)
    p.objective = f"Replicate [paper:{uuid.uuid4()}] and doi 10.5555/made.up"
    db.commit()
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    assert j["status"] == "integrity_failed" and len(j["citation_check"]["unknown_citations"]) == 2


def test_recheck_after_source_removed_and_restored(authed_client, db, owner_ctx):
    p, ps = _seed(db, owner_ctx.tenant_id)
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    victim = db.get(ResearchPaper, ps[0].id)
    db.delete(victim)
    db.commit()
    c = authed_client.post(f"{URL}/{j['id']}/check-citations")
    assert c.status_code == 200 and not c.json()["ok"]
    assert authed_client.get(f"{URL}/{j['id']}").json()["status"] == "integrity_failed"
    db.add(ResearchPaper(id=ps[0].id, tenant_id=owner_ctx.tenant_id, project_id=p.id, title="back", added_by=uuid.uuid4(),
                         doi="10.1234/abc0", external_id="ext0"))
    db.commit()
    c = authed_client.post(f"{URL}/{j['id']}/check-citations").json()
    assert c["ok"] and authed_client.get(f"{URL}/{j['id']}").json()["status"] == "generated"


def test_export_md_and_pdf(authed_client, db, owner_ctx):
    p, _ = _seed(db, owner_ctx.tenant_id)
    p.objective = "A <b>bold</b> & risky <para> objective"
    db.commit()
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    md = authed_client.get(f"{URL}/{j['id']}/export")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "## Objective" in md.text and "attachment" in md.headers["content-disposition"]
    pdf = authed_client.get(f"{URL}/{j['id']}/export", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"
    assert authed_client.get(f"{URL}/{j['id']}/export", params={"format": "docx"}).status_code == 422


def test_missing_refs_and_delete(authed_client, db, owner_ctx, reader):
    assert authed_client.post(URL, json={"project_id": str(uuid.uuid4())}).status_code == 404
    p, _ = _seed(db, owner_ctx.tenant_id)
    assert authed_client.post(URL, json={"project_id": str(p.id), "experiment_ids": [str(uuid.uuid4())]}).status_code == 404
    other = _exp(uuid.uuid4())
    reader.exps = [other]
    assert authed_client.post(URL, json={"project_id": str(p.id), "experiment_ids": [other["id"]]}).status_code == 422
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    assert authed_client.delete(f"{URL}/{j['id']}").status_code == 204
    assert authed_client.get(f"{URL}/{j['id']}").status_code == 404


def test_experiments_unavailable_without_module(authed_client, db, owner_ctx):
    p, _ = _seed(db, owner_ctx.tenant_id)
    r = authed_client.post(URL, json={"project_id": str(p.id), "experiment_ids": [str(uuid.uuid4())]})
    assert r.status_code in (404, 503)
    if r.status_code == 503:
        assert r.json()["error"]["code"] == "unavailable"


def test_rbac_and_tenant_isolation(authed_client, db, owner_ctx, as_user, make_ctx, tenant_b):
    p, _ = _seed(db, owner_ctx.tenant_id)
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    viewer = make_ctx(permissions={"research:read"})
    as_user(viewer)
    assert authed_client.get(f"{URL}/{j['id']}").status_code == 200
    assert authed_client.post(URL, json={"project_id": str(p.id)}).status_code == 403
    assert authed_client.get(f"{URL}/{j['id']}/export").status_code == 403
    assert authed_client.post(f"{URL}/{j['id']}/check-citations").status_code == 403
    assert authed_client.delete(f"{URL}/{j['id']}").status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{URL}/{j['id']}").status_code == 404
    assert authed_client.get(URL).json()["items"] == []
    assert authed_client.delete(f"{URL}/{j['id']}").status_code == 404
    assert authed_client.post(URL, json={"project_id": str(p.id)}).status_code == 404
    as_user(None)
    assert authed_client.get(URL).status_code == 401


def test_mutations_audited(authed_client, db, owner_ctx):
    from aurora.audit.models import AuditEvent
    p, _ = _seed(db, owner_ctx.tenant_id)
    j = authed_client.post(URL, json={"project_id": str(p.id)}).json()
    authed_client.get(f"{URL}/{j['id']}/export")
    authed_client.post(f"{URL}/{j['id']}/check-citations")
    authed_client.delete(f"{URL}/{j['id']}")
    db.expire_all()
    acts = {a for (a,) in db.query(AuditEvent.action).all()}
    assert {"research.report.create", "research.report.export", "research.report.check_citations",
            "research.report.delete"} <= acts


def test_unrecognised_citation_forms_are_unresolved_not_silently_passed() -> None:
    p = _P(uuid.uuid4(), doi="10.1234/abc0", url="https://example.org/p")
    text = "As shown by Smith et al. (2021) and arXiv:2101.99999, see PMID 12345678 and https://evil.example/x."
    chk = check_citations([text], [p])
    assert not chk.ok and len(chk.unknown_citations) == 4
    assert check_citations(["see https://example.org/p and 10.1234/abc0"], [p]).ok
    # a manual (never fetched) row's claimed external id is not a known source key
    m = _P(uuid.uuid4(), ext="2401.00001")
    m.source, m.retrieved_at = "arxiv", None
    assert not check_citations(["[cite:2401.00001]"], [m]).ok
