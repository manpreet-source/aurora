"""Tests build the upstream tables (agent_messages/collab) locally with the contract columns and real rows."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from aurora.clock import utcnow
from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, MetaData, String, Table, Uuid, insert


def _tables(engine):  # noqa: ANN001, ANN202
    md = MetaData()
    t = {
        "messages": Table(
            "agent_messages_messages",
            md,
            Column("id", Uuid, primary_key=True),
            Column("tenant_id", Uuid),
            Column("run_id", Uuid),
            Column("type", String),
            Column("sender", String),
            Column("recipient", String),
            Column("payload", JSON),
            Column("parent_message_id", Uuid),
            Column("created_at", DateTime(timezone=True)),
        ),
        "runs": Table(
            "agent_messages_runs",
            md,
            Column("id", Uuid, primary_key=True),
            Column("tenant_id", Uuid),
            Column("entry_agent", String),
            Column("simulated", Boolean),
            Column("created_at", DateTime(timezone=True)),
        ),
        "edges": Table(
            "agent_messages_edges",
            md,
            Column("id", Uuid, primary_key=True),
            Column("tenant_id", Uuid),
            Column("run_id", Uuid),
            Column("from_agent", String),
            Column("to_agent", String),
            Column("status", String),
            Column("depth", Integer),
            Column("created_at", DateTime(timezone=True)),
        ),
        "conflicts": Table(
            "agent_messages_conflicts",
            md,
            Column("id", Uuid, primary_key=True),
            Column("tenant_id", Uuid),
            Column("agents", JSON),
            Column("created_at", DateTime(timezone=True)),
        ),
        "feedback": Table(
            "collab_feedback",
            md,
            Column("id", Uuid, primary_key=True),
            Column("tenant_id", Uuid),
            Column("target_type", String),
            Column("target_id", String),
            Column("rating", Integer),
            Column("labels", JSON),
            Column("created_by", Uuid),
            Column("updated_at", DateTime(timezone=True)),
            Column("correctness", Boolean),
            Column("created_at", DateTime(timezone=True)),
        ),
    }
    md.create_all(engine)
    return t


@pytest.fixture
def seeded(app, client, tenant_a, tenant_b, db):  # noqa: ANN001, ANN201
    t = _tables(db.get_bind())
    now = utcnow()
    run_real, run_sim = uuid.uuid4(), uuid.uuid4()
    for rid, sim in ((run_real, False), (run_sim, True)):
        db.execute(
            insert(t["runs"]).values(
                id=rid, tenant_id=tenant_a, entry_agent="researcher", simulated=sim, created_at=now
            )
        )
    ids = []

    def msg(typ, sender, run, payload, parent=None, ago=60, tenant=tenant_a):  # noqa: ANN001, ANN202
        mid = uuid.uuid4()
        db.execute(
            insert(t["messages"]).values(
                id=mid,
                tenant_id=tenant,
                run_id=run,
                type=typ,
                sender=sender,
                recipient="supervisor",
                payload=payload,
                parent_message_id=parent,
                created_at=now - timedelta(seconds=ago),
            )
        )
        return mid

    task = msg("task", "supervisor", run_real, {}, ago=70)
    r1 = msg(
        "result",
        "researcher",
        run_real,
        {"cost_usd": 0.01, "total_tokens": 100, "tool_calls": 2},
        parent=task,
        ago=69,
    )  # 1000 ms by timestamps
    msg("result", "researcher", run_real, {"latency_ms": 300.0}, ago=50)
    msg("error", "researcher", run_real, {"latency_ms": 500.0}, ago=40)
    msg("result", "researcher", run_sim, {}, ago=30)
    msg("result", "programmer", run_real, {"latency_ms": 100.0}, ago=20)
    msg("result", "researcher", run_real, {}, ago=20, tenant=tenant_b)
    for st in ("completed", "rejected_cycle", "delegated", "failed"):
        db.execute(
            insert(t["edges"]).values(
                id=uuid.uuid4(),
                tenant_id=tenant_a,
                run_id=run_real,
                from_agent="supervisor",
                to_agent="researcher",
                status=st,
                depth=1,
                created_at=now,
            )
        )
    db.execute(
        insert(t["conflicts"]).values(
            id=uuid.uuid4(), tenant_id=tenant_a, agents=["supervisor", "researcher"], created_at=now
        )
    )
    for target_type, target, ok in (
        ("message", r1, True),
        ("agent_run", run_real, False),
        ("agent_run", run_sim, True),
    ):
        db.execute(
            insert(t["feedback"]).values(
                id=uuid.uuid4(),
                tenant_id=tenant_a,
                target_type=target_type,
                target_id=str(target),
                rating=1 if ok else -1,
                labels=[],
                created_by=uuid.uuid4(),
                updated_at=now,
                correctness=ok,
                created_at=now,
            )
        )
    db.execute(
        insert(t["feedback"]).values(
            id=uuid.uuid4(),
            tenant_id=tenant_a,
            target_type="message",
            target_id=str(r1),
            rating=0,
            labels=[],
            created_by=uuid.uuid4(),
            updated_at=now,
            correctness=None,
            created_at=now,
        )
    )
    db.commit()
    return ids


def test_empty_when_no_data(authed_client):  # noqa: ANN001, ANN201
    r = authed_client.get("/api/v1/agent-analytics/agents")
    assert r.status_code == 200
    body = r.json()
    assert body["items"] == []
    assert any("no agent executions" in n for n in body["notes"])
    one = authed_client.get("/api/v1/agent-analytics/agents/researcher").json()
    assert one["runs"] == 0 and one["reliability"] is None and one["accuracy"] is None
    assert one["avg_latency_ms"] is None and one["cost_usd"] is None


def test_metrics_from_records(authed_client, seeded):  # noqa: ANN001, ANN201
    s = authed_client.get("/api/v1/agent-analytics/agents/researcher").json()
    assert (s["runs"], s["successes"], s["failures"]) == (4, 3, 1)
    assert s["reliability"] == 0.75
    assert s["simulated_runs"] == 1
    assert (
        s["accuracy_n"] == 2 and s["accuracy"] == 0.5
    )  # simulated run feedback excluded, null correctness ignored
    assert s["avg_latency_ms"] == pytest.approx((1000 + 300 + 500) / 3)
    assert s["p95_latency_ms"] == 1000
    assert s["cost_usd"] == pytest.approx(0.01) and s["total_tokens"] == 100 and s["tool_calls"] == 2
    assert s["conflicts"] == 1
    sup = authed_client.get("/api/v1/agent-analytics/agents/supervisor").json()
    assert sup["delegations"] == 4 and sup["collaboration_quality"] == pytest.approx((2 - 1) / 4)
    assert sup["accuracy"] is None
    lst = authed_client.get("/api/v1/agent-analytics/agents").json()
    assert [i["agent_key"] for i in lst["items"]] == ["programmer", "researcher", "supervisor"]


def test_tenant_isolation(authed_client, seeded, as_user, make_ctx, tenant_b):  # noqa: ANN001, ANN201
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    items = authed_client.get("/api/v1/agent-analytics/agents").json()["items"]
    assert [(i["agent_key"], i["runs"]) for i in items] == [("researcher", 1)]


def test_range_excludes(authed_client, seeded):  # noqa: ANN001, ANN201
    old = (utcnow() - timedelta(days=2)).isoformat()
    older = (utcnow() - timedelta(days=3)).isoformat()
    r = authed_client.get("/api/v1/agent-analytics/agents", params={"since": older, "until": old}).json()
    assert r["items"] == []


def test_compare(authed_client, seeded):  # noqa: ANN001, ANN201
    r = authed_client.post(
        "/api/v1/agent-analytics/compare", json={"agent_keys": ["researcher", "programmer", "ghost"]}
    )
    assert r.status_code == 200
    rows = {x["metric"]: x for x in r.json()["rows"]}
    assert rows["reliability"]["values"] == {"researcher": 0.75, "programmer": 1.0, "ghost": None}
    assert rows["reliability"]["best"] == "programmer"
    assert rows["avg_latency_ms"]["best"] == "programmer"
    assert rows["accuracy"]["best"] is None  # only one agent has data
    assert any("ghost" in n for n in r.json()["notes"])
    assert (
        authed_client.post("/api/v1/agent-analytics/compare", json={"agent_keys": ["a"]}).status_code == 422
    )


def test_permission_required(authed_client, as_user, make_ctx):  # noqa: ANN001, ANN201
    as_user(make_ctx(permissions={"system:read"}))
    assert authed_client.get("/api/v1/agent-analytics/agents").status_code == 403
    assert (
        authed_client.post("/api/v1/agent-analytics/compare", json={"agent_keys": ["a", "b"]}).status_code
        == 403
    )
