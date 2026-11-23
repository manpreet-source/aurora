"""HTTP surface: auth, RBAC, seeding and invoke through the router (real app, stubbed dependencies)."""

from __future__ import annotations

import pytest
from aurora.agent_roster import ports

pytestmark = pytest.mark.usefixtures("fake_registry")


def test_requires_authentication(client):
    assert client.get("/api/v1/agent-roster").status_code == 401
    assert client.post("/api/v1/agent-roster/seed").status_code == 401
    assert client.post("/api/v1/agent-roster/reasoning/invoke", json={"input": "x"}).status_code == 401


def test_rbac_viewer_can_read_but_not_seed_or_invoke(client, as_user, make_ctx):
    as_user(make_ctx(permissions={"agents:read"}))
    assert client.get("/api/v1/agent-roster").status_code == 200
    assert client.post("/api/v1/agent-roster/seed").status_code == 403
    assert client.post("/api/v1/agent-roster/reasoning/invoke", json={"input": "x"}).status_code == 403
    as_user(make_ctx(permissions={"agents:run"}))
    assert client.get("/api/v1/agent-roster").status_code == 403


def test_seed_list_invoke_flow(authed_client, stub_llm):
    c = authed_client
    r = c.get("/api/v1/agent-roster")
    assert r.status_code == 200 and len(r.json()) == 12 and not any(e["seeded"] for e in r.json())
    s = c.post("/api/v1/agent-roster/seed").json()
    assert len(s["created"]) == 12
    assert c.post("/api/v1/agent-roster/seed").json()["created"] == []
    assert all(e["enabled"] for e in c.get("/api/v1/agent-roster").json())
    stub_llm.script(["STEP: add\nANSWER: 4"])
    r = c.post("/api/v1/agent-roster/reasoning/invoke", json={"input": "2+2?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "succeeded" and body["simulated"] is True and body["output"]["answer"] == "4"
    assert body["agent_key"] == "reasoning" and body["output"]["trace_summary"] == ["add"]


def test_invoke_validation_and_unknown_key(authed_client):
    c = authed_client
    assert c.post("/api/v1/agent-roster/reasoning/invoke", json={"input": ""}).status_code == 422
    assert c.post("/api/v1/agent-roster/reasoning/invoke", json={"input": "x", "bogus": 1}).status_code == 422
    assert c.post("/api/v1/agent-roster/nope/invoke", json={"input": "x"}).status_code == 404


def test_underscore_context_keys_cannot_inject_runtime(authed_client, stub_llm):
    c = authed_client
    c.post("/api/v1/agent-roster/seed")
    r = c.post("/api/v1/agent-roster/supervisor/invoke", json={"input": "x", "context": {"_runtime": "evil"}})
    assert r.status_code == 200 and "evil" not in r.text


def test_cross_tenant_runs_are_not_visible(app, client, as_user, make_ctx, tenant_b, stub_llm):
    from aurora.agent_roster.models import RosterInvocation
    from sqlalchemy import select

    as_user(make_ctx(["owner"]))
    client.post("/api/v1/agent-roster/seed")
    stub_llm.script(["ANSWER: 1"])
    client.post("/api/v1/agent-roster/reasoning/invoke", json={"input": "q"})
    s = app.state.session_factory()
    s.info["tenant_id"] = tenant_b
    assert s.execute(select(RosterInvocation)).scalars().all() == []
    s.close()
    assert ports.registry_available()
