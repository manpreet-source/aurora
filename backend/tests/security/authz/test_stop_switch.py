"""STOP: who can pull it, what it halts (real chat/task endpoints), tenant scoping, persistence, release."""

from __future__ import annotations

import pytest
from aurora.security import service
from aurora.security.risk import tool_allowlist
from fastapi.testclient import TestClient

from .conftest import P, World

NOOP = {"kind": "system.noop", "title": "noop", "input": {}}
CHAT = {"message": "hello"}


@pytest.fixture(autouse=True)
def _clean():  # noqa: ANN202
    service.clear_stop_cache()
    tool_allowlist.clear()
    yield
    service.clear_stop_cache()
    tool_allowlist.clear()


def _stop(c: TestClient, h: dict[str, str], scope: str = "all"):  # noqa: ANN202
    return c.post(f"{P}/security/stop", headers=h, json={"scope": scope, "reason": "authz test"})


@pytest.mark.parametrize("role", ["viewer", "analyst"])
def test_only_stop_holders_can_engage_or_release(world: World, role: str) -> None:
    c = world.client
    assert _stop(c, world.h[role]).status_code == 403
    assert c.post(f"{P}/security/stop/release", headers=world.h[role]).status_code == 403
    assert c.get(f"{P}/security/stop", headers=world.h["owner"]).json()["active"] is False


def test_stop_all_halts_chat_tasks_and_tools_then_release_restores(world: World) -> None:
    c, op = world.client, world.h["operator"]
    assert c.post(f"{P}/tasks", headers=op, json=NOOP).status_code in (200, 201, 202)  # control: works before STOP
    assert _stop(c, op).status_code == 200
    r = c.post(f"{P}/tasks", headers=op, json=NOOP)
    assert r.status_code == 423 and r.json()["error"]["code"] == "system_stopped", r.text
    r = c.post(f"{P}/chat/stream", headers=op, json=CHAT)
    assert r.status_code == 423 and r.json()["error"]["code"] == "system_stopped", r.text
    ev = c.post(f"{P}/security/evaluate", headers=op, json={"action": "chat.generate"}).json()
    assert ev["decision"] == "deny" and "STOP" in ev["reasons"][0]
    # roles cannot bypass it, including owner
    for role in ("owner", "admin", "analyst"):
        assert c.post(f"{P}/tasks", headers=world.h[role], json=NOOP).status_code in (403, 423)
    assert c.post(f"{P}/tasks", headers=world.h["owner"], json=NOOP).status_code == 423
    # persisted, not only cached
    service.clear_stop_cache()
    assert c.get(f"{P}/security/stop", headers=world.h["viewer"]).json()["active"] is True
    # a non-privileged role cannot lift it
    assert c.post(f"{P}/security/stop/release", headers=world.h["analyst"]).status_code == 403
    assert c.get(f"{P}/security/stop", headers=world.h["viewer"]).json()["active"] is True
    assert c.post(f"{P}/security/stop/release", headers=op).json()["active"] is False
    assert c.post(f"{P}/tasks", headers=op, json=NOOP).status_code in (200, 201, 202)


def test_stop_scope_tasks_blocks_tasks_only(world: World) -> None:
    c, op = world.client, world.h["operator"]
    assert _stop(c, op, "tasks").status_code == 200
    assert c.post(f"{P}/tasks", headers=op, json=NOOP).status_code == 423
    r = c.post(f"{P}/chat/stream", headers=op, json=CHAT)
    assert r.status_code != 423, "scope=tasks must not block chat generation"


def test_stop_is_tenant_scoped(world: World) -> None:
    c = world.client
    assert _stop(c, world.h["operator"]).status_code == 200
    assert c.get(f"{P}/security/stop", headers=world.b_owner).json()["active"] is False
    assert c.post(f"{P}/tasks", headers=world.b_owner, json=NOOP).status_code in (200, 201, 202)
    # tenant B cannot release tenant A's STOP (its release only touches B)
    c.post(f"{P}/security/stop/release", headers=world.b_owner)
    assert c.get(f"{P}/security/stop", headers=world.h["owner"]).json()["active"] is True


def test_stop_validation_and_audit_trail(world: World) -> None:
    c, op = world.client, world.h["operator"]
    for body in ({"reason": "ab"}, {"scope": "everything", "reason": "valid reason"}, {}, {"reason": "x" * 501}):
        assert c.post(f"{P}/security/stop", headers=op, json=body).status_code == 422
    assert c.get(f"{P}/security/stop", headers=op).json()["active"] is False
    assert _stop(c, op).status_code == 200
    r = c.get(f"{P}/audit/events", headers=world.h["admin"])
    if r.status_code == 200:
        assert "security.stop.engage" in str(r.json()), "STOP engage must be audited"


def test_stop_scope_generation_blocks_chat(world: World) -> None:
    c, op = world.client, world.h["operator"]
    assert _stop(c, op, "generation").status_code == 200
    r = c.post(f"{P}/chat/stream", headers=op, json=CHAT)
    assert r.status_code == 423 and r.json()["error"]["code"] == "system_stopped", r.text


def test_custom_policy_cannot_allow_code_exec(world: World) -> None:
    c, ow = world.client, world.h["owner"]
    r = c.post(f"{P}/security/policies", headers=ow, json={
        "name": "mine", "action_pattern": "code.exec.python", "decision": "allow", "risk_level": "low"})
    assert r.status_code == 201, r.text
    ev = c.post(f"{P}/security/evaluate", headers=ow, json={"action": "code.exec.python"}).json()
    assert ev["decision"] == "require_approval" and ev["risk_level"] == "critical"
