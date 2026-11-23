from __future__ import annotations

import csv
import io
import uuid
from datetime import timedelta

import pytest
from aurora import registry
from aurora.clock import utcnow
from aurora.contracts.system import OVERVIEW_SECTIONS
from aurora.system import service

API = "/api/v1"


def _status(app):
    return {m.name: m.status for m in app.state.module_status}


def test_module_loaded(app):
    assert _status(app)["system"] == "loaded"


def test_auth_and_rbac(client, as_user, make_ctx):
    for path in ("/overview/state", "/system/modules", "/system/version", "/settings",
                 "/system/analytics/query", "/system/analytics/export"):
        assert client.get(API + path).status_code == 401
    as_user(make_ctx(permissions=set()))
    for path in ("/overview/state", "/system/modules", "/system/version", "/settings"):
        r = client.get(API + path)
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    as_user(make_ctx(permissions={"settings:read"}))
    assert client.get(API + "/settings").status_code == 200
    assert client.patch(API + "/settings", json={"chat_max_tokens": 5}).status_code == 403
    as_user(make_ctx(permissions={"system:read"}))
    assert client.get(API + "/analytics/none").status_code == 404
    # usage dataset additionally needs budgets:read
    assert client.get(API + "/system/analytics/query?dataset=usage").status_code == 403


def test_overview_idle_is_honest(authed_client, app):
    r = authed_client.get(API + "/overview/state")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["system"]["database"] == "sqlite" and d["system"]["version"]
    names = {m["name"] for m in d["modules"]}
    assert {"agents", "quantum", "system"} <= names
    planned = {m["name"]: m for m in d["modules"] if m["maturity"] != "implemented"}
    # quantum is research/planned until its module loads; once loaded it is `simulated`, never `implemented`
    assert planned["quantum"]["status"] in {"research", "active"}
    # every section is either real data or listed as unavailable; nothing in between
    for sec in OVERVIEW_SECTIONS:
        assert (d[sec] is None) == (sec in d["unavailable"])
    if d["tasks"] is not None:
        assert d["tasks"]["running"] == 0 and d["tasks"]["recent"] == []
    if d["usage_24h"] is not None:
        assert d["usage_24h"]["requests"] == 0


def test_overview_contributors_composed_and_failures_isolated(authed_client, monkeypatch):
    def good(db, ctx):
        return {"records": 3, "unverified": 1, "quarantined": 0}

    def boom(db, ctx):
        raise RuntimeError("secret internals")

    def bad_shape(db, ctx):
        return {"nope": 1}

    def stop(db, ctx):
        return {"stop_active": True, "pending_approvals": 2, "blocked_24h": 0, "findings_24h": 0}

    def models(db, ctx):
        return {"providers_total": 1, "providers_healthy": 1, "models_enabled": 1, "circuits_open": 1,
                "simulated_only": True}

    def aud(db, ctx):
        return {"chain_valid": False, "events_total": 4, "last_event_at": None}

    monkeypatch.setattr(registry, "_overview", {"memory": good, "tasks": boom, "conversations": bad_shape,
                                                "security": stop, "models": models, "audit": aud})
    d = authed_client.get(API + "/overview/state").json()
    assert d["memory"] == {"records": 3, "unverified": 1, "quarantined": 0}
    assert d["tasks"] is None and d["conversations"] is None
    assert {"tasks", "conversations", "compute", "budgets"} <= set(d["unavailable"])
    assert "secret internals" not in str(d)
    msgs = " ".join(a["message"] for a in d["alerts"])
    assert "STOP is active" in msgs and "circuit" in msgs and "hash chain" in msgs and "pending" in msgs
    assert any("deterministic local fallback" in n for n in d["honesty_notes"])
    assert d["system"]["status"] == "degraded"
    sev = {a["severity"] for a in d["alerts"]}
    assert "critical" in sev


def test_overview_slow_contributor_marked_unavailable(authed_client, monkeypatch):
    import time

    monkeypatch.setattr(service, "CONTRIBUTOR_BUDGET_SECONDS", 0.01)
    monkeypatch.setattr(registry, "_overview", {"memory": lambda db, ctx: (time.sleep(0.05),
                        {"records": 1, "unverified": 0, "quarantined": 0})[1]})
    d = authed_client.get(API + "/overview/state").json()
    assert d["memory"] is None and "memory" in d["unavailable"]


def test_version_and_modules(authed_client):
    v = authed_client.get(API + "/system/version").json()
    assert v["version"] and v["environment"] == "test"
    mods = authed_client.get(API + "/system/modules").json()
    by = {m["name"]: m for m in mods}
    assert by["system"]["status"] == "active" and by["system"]["maturity"] == "implemented"
    # capabilities are honest: planned/research until a backing module is loaded, and never `implemented` rows
    assert by["robotics"]["status"] in {"research", "active"} and by["agents"]["status"] in {"planned", "active"}
    assert all(m["maturity"] != "implemented" for m in mods if m["name"] in ("agents", "robotics", "quantum"))


def test_settings_defaults_update_validation(authed_client, db, owner_ctx):
    c = authed_client
    d = c.get(API + "/settings").json()
    assert d["chat_temperature"] == 0.2 and d["allow_cloud_compute"] is False and d["theme"] == "dark"
    r = c.patch(API + "/settings", json={"chat_temperature": 0.7, "memory_default_retention_days": 30})
    assert r.status_code == 200, r.text
    assert r.json()["chat_temperature"] == 0.7 and r.json()["chat_max_tokens"] == 1024
    # partial update keeps others; explicit null clears nullable fields
    r = c.patch(API + "/settings", json={"memory_default_retention_days": None})
    assert r.json()["memory_default_retention_days"] is None and r.json()["chat_temperature"] == 0.7
    assert c.get(API + "/settings").json()["chat_temperature"] == 0.7
    assert service.get_settings(db, owner_ctx).chat_temperature == 0.7
    for bad in ({"chat_temperature": 3}, {"chat_max_tokens": 0}, {"bogus": 1}, {"chat_max_tokens": None},
                {"default_model_id": str(uuid.uuid4())}):
        r = c.patch(API + "/settings", json=bad)
        assert r.status_code == 422, (bad, r.text)
        assert r.json()["error"]["code"] == "validation_error" or "known model" in r.json()["error"]["message"] \
            or "null" in r.json()["error"]["message"]


def test_settings_audited(authed_client, db, owner_ctx):
    authed_client.patch(API + "/settings", json={"allow_cloud_compute": True})
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select

    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "settings.update")).scalars().all()
    assert len(ev) == 1
    assert ev[0].details["changed"]["allow_cloud_compute"] == {"from": False, "to": True}


def test_settings_default_model_must_exist(authed_client):
    from aurora.gateway_routing import service as routing  # noqa: F401

    models = authed_client.get(API + "/models").json()
    if not models:
        pytest.skip("no models seeded")
    mid = models[0]["id"]
    assert authed_client.patch(API + "/settings", json={"default_model_id": mid}).json()["default_model_id"] == mid


def test_settings_tenant_isolation(client, as_user, make_ctx, tenant_b):
    as_user(make_ctx(["owner"]))
    client.patch(API + "/settings", json={"chat_max_tokens": 77})
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert client.get(API + "/settings").json()["chat_max_tokens"] == 1024
    client.patch(API + "/settings", json={"chat_max_tokens": 5})
    as_user(make_ctx(["owner"]))
    assert client.get(API + "/settings").json()["chat_max_tokens"] == 77


def test_analytics_validation(authed_client):
    c = authed_client
    q = API + "/system/analytics/query"
    assert c.get(q, params={"dataset": "nope"}).status_code == 422
    assert c.get(q, params={"dataset": "usage", "group_by": "status"}).status_code == 422
    assert c.get(q, params={"since": "2026-02-01", "until": "2026-01-01"}).status_code == 422
    assert c.get(q, params={"since": "2020-01-01", "until": "2026-01-01"}).status_code == 422
    assert c.get(API + "/system/analytics/export", params={"format": "xml"}).status_code == 422


def test_analytics_usage_empty_and_real(authed_client, db, owner_ctx, tenant_b):
    c = authed_client
    d = c.get(API + "/system/analytics/query", params={"dataset": "usage", "group_by": "model"}).json()
    assert d["rows"] == [] and d["totals"]["requests"] == 0
    from aurora.gateway_routing.models import UsageRow

    now = utcnow()
    db.add_all([
        UsageRow(tenant_id=owner_ctx.tenant_id, created_at=now - timedelta(hours=1), model_name="=evil()",
                 provider_name="p", prompt_tokens=10, completion_tokens=5, cost_usd=0.5, latency_ms=100.0,
                 simulated=True),
        UsageRow(tenant_id=owner_ctx.tenant_id, created_at=now - timedelta(hours=2), model_name="m2",
                 provider_name="p", prompt_tokens=1, completion_tokens=1, ok=False, latency_ms=50.0),
        UsageRow(tenant_id=owner_ctx.tenant_id, created_at=now - timedelta(days=30), model_name="old"),
        UsageRow(tenant_id=tenant_b, created_at=now - timedelta(hours=1), model_name="other-tenant",
                 prompt_tokens=999),
    ])
    db.commit()
    d = c.get(API + "/system/analytics/query", params={"dataset": "usage", "group_by": "model"}).json()
    assert {r["key"] for r in d["rows"]} == {"=evil()", "m2"}
    assert d["totals"]["requests"] == 2 and d["totals"]["total_tokens"] == 17
    assert d["totals"]["errors"] == 1 and d["totals"]["simulated_requests"] == 1
    assert d["notes"]
    # date filter narrows to include the old row
    since = (now - timedelta(days=60)).date().isoformat()
    d = c.get(API + "/system/analytics/query", params={"dataset": "usage", "group_by": "none", "since": since}).json()
    assert d["totals"]["requests"] == 3 and d["rows"] == []

    r = c.get(API + "/system/analytics/export", params={"dataset": "usage", "group_by": "model", "format": "csv"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and ".csv" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][:3] == ["key", "requests", "errors"]
    keys = {x[0] for x in rows[1:]}
    assert "'=evil()" in keys and "=evil()" not in keys  # formula injection neutralised
    j = c.get(API + "/system/analytics/export", params={"dataset": "usage", "group_by": "day", "format": "json"})
    assert j.status_code == 200 and j.json()["totals"]["requests"] == 2
    assert "other-tenant" not in r.text

    from aurora.audit.models import AuditEvent
    from sqlalchemy import select

    n = len(db.execute(select(AuditEvent).where(AuditEvent.action == "analytics.export")).scalars().all())
    assert n == 2


def test_analytics_tasks(authed_client):
    c = authed_client
    d = c.get(API + "/system/analytics/query", params={"dataset": "tasks", "group_by": "status"})
    assert d.status_code == 200, d.text
    assert d.json()["totals"]["tasks"] == 0 and d.json()["rows"] == []
    r = c.post(API + "/tasks", json={"kind": "system.noop", "title": "t1", "input": {"steps": 1, "step_seconds": 0}})
    if r.status_code not in (200, 201, 202):
        pytest.skip(f"tasks submit unavailable: {r.status_code}")
    d = c.get(API + "/system/analytics/query", params={"dataset": "tasks", "group_by": "kind"}).json()
    assert d["totals"]["tasks"] == 1 and d["rows"][0]["key"] == "system.noop"
    csv_r = c.get(API + "/system/analytics/export", params={"dataset": "tasks", "group_by": "none"})
    assert csv_r.status_code == 200 and csv_r.text.splitlines()[0].startswith("key,tasks")


def test_csv_cell_numbers_untouched():
    assert service._csv_cell(-5) == "-5" and service._csv_cell("-x") == "'-x" and service._csv_cell(None) == ""


def test_optional_overview_sections_omitted_when_absent_and_reported_when_failing(authed_client, monkeypatch):
    from aurora import registry
    from aurora.contracts.system import OVERVIEW_OPTIONAL_SECTIONS

    monkeypatch.setattr(registry, "_overview", {})  # the real app's modules contribute sections; start from "none loaded"
    d = authed_client.get(API + "/overview/state").json()
    assert not any(k in d for k in OVERVIEW_OPTIONAL_SECTIONS), "absent modules must not appear (and are not 'unavailable')"
    assert not set(OVERVIEW_OPTIONAL_SECTIONS) & set(d["unavailable"])

    monkeypatch.setitem(registry._overview, "agents", lambda db, ctx: {"defined": 12, "enabled": 12, "runs_24h": 0,
                                                                       "running": 0, "failed_24h": 0})
    monkeypatch.setitem(registry._overview, "research", lambda db, ctx: {"nope": 1})
    d = authed_client.get(API + "/overview/state").json()
    assert d["agents"]["defined"] == 12
    assert "research" not in d and "research" in d["unavailable"]


def test_module_maturity_is_capped_by_spec_and_module_export(app, monkeypatch):
    import sys
    import types

    from aurora.system import service

    assert str(service._maturity("quantum", "simulated")) == "simulated"
    fake = types.ModuleType("aurora.fake_mod")
    fake.MATURITY = "research"
    monkeypatch.setitem(sys.modules, "aurora.fake_mod", fake)
    assert str(service._maturity("fake_mod", "partial")) == "research"  # may lower
    fake.MATURITY = "implemented"
    assert str(service._maturity("fake_mod", "partial")) == "partial"  # may never raise
