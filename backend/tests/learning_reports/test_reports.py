"""learning_reports: real-data aggregation, honest empty state, markdown export, RBAC, tenant isolation, audit."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from aurora.audit.models import AuditEvent  # noqa: F401
from aurora.clock import utcnow
from aurora.contracts.learning_reports import Period
from aurora.db import Base
from aurora.gateway_routing.models import UsageRow
from aurora.learning_reports import collect
from aurora.tasks.models import TasksTask
from sqlalchemy import JSON, Column, MetaData, String, Table, Uuid, insert
from sqlalchemy.orm import Session

URL = "/api/v1/learning/reports"


def _task(db, tenant, kind="learning.source_scan", status="succeeded", result=None, when=None):
    t = TasksTask(tenant_id=tenant, created_by=uuid.uuid4(), kind=kind, title=kind, status=status, result=result)
    db.add(t)
    db.flush()
    if when:
        t.created_at = when
    return t


def _usage(db, tenant, task_id, cost=0.5, simulated=False, when=None):
    db.add(UsageRow(tenant_id=tenant, created_at=when or utcnow(), prompt_tokens=10, completion_tokens=5, cost_usd=cost,
                    simulated=simulated, task_id=task_id))


def test_empty_state_is_honest(authed_client):
    r = authed_client.post(URL, json={"period": "daily"})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["empty"] is True and "Nothing ran" in j["summary"] and j["created_by"] is not None
    m = j["metrics"]
    assert m["jobs_run"] == 0 and m["cost_usd"] == 0 and m["latest_scores"] == [] and m["tokens"] == 0
    md = authed_client.get(f"{URL}/{j['id']}/export")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"] and md.headers["x-content-type-options"] == "nosniff"
    assert "Nothing ran" in md.text and "## Metrics" not in md.text


def test_report_from_real_tasks_and_usage(authed_client, db, owner_ctx):
    t = owner_ctx.tenant_id
    a = _task(db, t, result={"sources_processed": 4})
    b = _task(db, t, status="failed")
    _task(db, t, kind="chat.reply")  # not a learning kind: ignored
    _task(db, t, when=utcnow() - timedelta(days=3))  # outside daily window
    _usage(db, t, a.id, 0.25, simulated=True)
    _usage(db, t, a.id, 0.25)
    _usage(db, t, None, 9.0)  # unattributed spend is not learning cost
    db.commit()
    j = authed_client.post(URL, json={"period": "daily"}).json()
    m = j["metrics"]
    assert not j["empty"] and m["jobs_run"] == 2 and m["jobs_failed"] == 1 and m["sources_processed"] == 4
    assert m["cost_usd"] == 0.5 and m["tokens"] == 30 and m["simulated_requests"] == 1
    jobs = next(s for s in j["sections"] if s["title"] == "Jobs")
    assert set(jobs["record_refs"]) == {str(a.id), str(b.id)}
    weekly = authed_client.post(URL, json={"period": "weekly"}).json()
    assert weekly["metrics"]["jobs_run"] == 3
    for sec in j["sections"]:
        if sec["title"] == "Data sources unavailable":
            assert "not available" in sec["markdown"]
    md = authed_client.get(f"{URL}/{j['id']}/export").text
    assert "## Metrics" in md and "- jobs_run: 2" in md


def test_anchor_date_window(authed_client, db, owner_ctx):
    when = datetime(2025, 3, 10, 12, tzinfo=UTC)
    _task(db, owner_ctx.tenant_id, when=when)
    db.commit()
    hit = authed_client.post(URL, json={"period": "daily", "anchor_date": "2025-03-10"}).json()
    miss = authed_client.post(URL, json={"period": "daily", "anchor_date": "2025-03-11"}).json()
    assert hit["metrics"]["jobs_run"] == 1 and miss["empty"] and miss["period_start"].startswith("2025-03-11")
    wk = authed_client.post(URL, json={"period": "weekly", "anchor_date": "2025-03-11"}).json()
    assert wk["metrics"]["jobs_run"] == 1


@pytest.fixture
def stub_tables(monkeypatch):
    """Local stand-ins (separate MetaData) for validation/eval tables owned by other modules."""
    md = MetaData()
    val = Table("v", md, Column("id", Uuid, primary_key=True), Column("tenant_id", Uuid), Column("status", String),
                Column("reasons", JSON), Column("source_ref", String), Column("created_at", collect.Base.metadata.tables[
                    "tasks_task"].c.created_at.type))
    ev = Table("e", md, Column("id", Uuid, primary_key=True), Column("tenant_id", Uuid), Column("state", String),
               Column("simulated", String), Column("created_at", val.c.created_at.type))
    it = Table("i", md, Column("id", Uuid, primary_key=True), Column("tenant_id", Uuid), Column("run_id", Uuid),
               Column("suite_key", String), Column("verdict", String))
    orig = collect.find_table

    def fake(names, required):
        if names[0].startswith("learning_validation"):
            return val
        if names[0] == "eval_bench_run":
            return ev
        if names[0] == "eval_bench_item":
            return it
        return orig(names, required)

    monkeypatch.setattr(collect, "find_table", fake)
    return val, ev, it, md


def test_validation_and_eval_aggregation(authed_client, db, owner_ctx, stub_tables):
    val, ev, it, md = stub_tables
    md.create_all(db.get_bind())
    t, now = owner_ctx.tenant_id, utcnow()
    for st, reasons, src in [("accepted", [], "u1"), ("rejected", ["unknown licence"], "u2"),
                             ("rejected", ["unknown licence", "low score"], "u3")]:
        db.execute(insert(val).values(id=uuid.uuid4(), tenant_id=t, status=st, reasons=reasons, source_ref=src, created_at=now))
    db.execute(insert(val).values(id=uuid.uuid4(), tenant_id=uuid.uuid4(), status="accepted", reasons=[], source_ref="x",
                                  created_at=now))  # other tenant
    rid = uuid.uuid4()
    db.execute(insert(ev).values(id=rid, tenant_id=t, state="completed", simulated=None, created_at=now))
    for suite, verdict in (("qa", "passed"), ("qa", "passed"), ("qa", "passed"), ("qa", "failed"), ("qa", "error"),
                           ("code", "error"), ("code", "skipped")):
        db.execute(insert(it).values(id=uuid.uuid4(), tenant_id=t, run_id=rid, suite_key=suite, verdict=verdict))
    db.commit()
    j = authed_client.post(URL, json={"period": "daily"}).json()
    m = j["metrics"]
    assert not j["empty"] and m["records_created"] == 1 and m["records_rejected"] == 2 and m["sources_processed"] == 3
    assert m["top_reject_reasons"][0] == {"reason": "unknown licence", "count": 2}
    assert m["evaluations_run"] == 1 and m["latest_scores"] == [
        {"suite": "qa", "score": 0.75, "run_id": str(rid), "simulated": False}]
    md.drop_all(db.get_bind())


def test_list_get_filter_pagination_and_tenant_isolation(authed_client, db, owner_ctx, make_ctx, as_user, tenant_b):
    ids = [authed_client.post(URL, json={"period": p}).json()["id"] for p in ("daily", "weekly", "daily")]
    page = authed_client.get(URL, params={"limit": 2}).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    only = authed_client.get(URL, params={"period": "weekly"}).json()["items"]
    assert [i["id"] for i in only] == [ids[1]]
    assert authed_client.get(f"{URL}/{ids[0]}").json()["period"] == "daily"
    assert authed_client.get(f"{URL}/{uuid.uuid4()}").status_code == 404
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{URL}/{ids[0]}").status_code == 404
    assert authed_client.get(f"{URL}/{ids[0]}/export").status_code == 404
    assert authed_client.get(URL).json()["items"] == []


def test_rbac(authed_client, make_ctx, as_user):
    as_user(make_ctx(permissions={"learning:read"}))
    assert authed_client.post(URL, json={"period": "daily"}).status_code == 403
    assert authed_client.get(URL).status_code == 200
    as_user(make_ctx(permissions={"learning:run"}))
    assert authed_client.get(URL).status_code == 403
    assert authed_client.post(URL, json={"period": "daily"}).status_code == 201
    as_user(None)
    assert authed_client.get(URL).status_code in (401, 403)
    assert authed_client.post(URL, json={"period": "bogus"}).status_code in (401, 403, 422)


def test_audit_event_recorded(authed_client, db):
    from aurora.audit.models import AuditEvent as AE
    rid = authed_client.post(URL, json={"period": "monthly"}).json()["id"]
    db.expire_all()
    rows = db.query(AE).filter(AE.action == "learning.report.create").all()
    assert len(rows) == 1 and str(rows[0].resource_id) == rid


def test_service_scheduled_report_has_no_creator(db, owner_ctx):
    from aurora.learning_reports.service import generate_report
    r = generate_report(db, owner_ctx.tenant_id, Period.daily)
    assert r.created_by is None and r.empty
    assert isinstance(Base.metadata.tables["learning_reports_report"].c.tenant_id, Column)
    assert isinstance(db, Session)
