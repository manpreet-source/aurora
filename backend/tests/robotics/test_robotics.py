"""robotics: real routes against SQLite; simulated arm; real adapters unavailable; approvals bound to exact action."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from aurora.contracts.robotics import AdapterKind
from aurora.robotics.adapters import SimulatedArm, UnavailableAdapter
from aurora.robotics.service import params_hash

B = "/api/v1/robotics"


def mkdev(c: Any, **kw: Any) -> dict[str, Any]:
    r = c.post(f"{B}/devices", json={"name": "arm1", "adapter": "simulated_arm", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def approve(c: Any, as_user: Any, make_ctx: Any, owner_ctx: Any, aid: str) -> None:
    as_user(make_ctx(["owner"]))  # different user = approver
    r = c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    as_user(owner_ctx)


def test_adapters_honest(authed_client: Any) -> None:
    rows = {a["name"]: a for a in authed_client.get(f"{B}/adapters").json()}
    assert rows["simulated_arm"]["availability"] == "simulation" and rows["simulated_arm"]["kind"] == "simulated"
    for n in ("ros2", "serial"):
        assert rows[n]["availability"] == "unavailable" and rows[n]["kind"] == "real"


def test_real_adapter_device_503(authed_client: Any) -> None:
    r = authed_client.post(f"{B}/devices", json={"name": "r", "adapter": "ros2"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"
    assert authed_client.post(f"{B}/devices", json={"name": "r", "adapter": "nope"}).status_code == 422


def test_device_lifecycle_and_state(authed_client: Any) -> None:
    d = mkdev(authed_client)
    assert d["simulated"] and d["availability"] == "simulation" and d["kind"] == AdapterKind.simulated.value
    st = authed_client.get(f"{B}/devices/{d['id']}/state").json()
    assert st["simulated"] is True and "SIMULATION" in st["state"]["label"]
    assert len(authed_client.get(f"{B}/devices").json()) == 1
    assert authed_client.delete(f"{B}/devices/{d['id']}").status_code == 204
    assert authed_client.get(f"{B}/devices/{d['id']}").status_code == 404


def test_profile_validation(authed_client: Any) -> None:
    ok = authed_client.post(f"{B}/profiles", json={"name": "p", "adapter": "simulated_arm",
                                                   "limits": {"max_joint_step_deg": 30}})
    assert ok.status_code == 201 and ok.json()["limits"]["max_joint_step_deg"] == 30
    assert authed_client.post(f"{B}/profiles", json={"name": "p", "adapter": "simulated_arm",
                                                     "limits": {"bogus": 1}}).status_code == 422
    assert authed_client.post(f"{B}/profiles", json={"name": "p", "adapter": "x"}).status_code == 422
    assert len(authed_client.get(f"{B}/profiles").json()) == 1
    bad = authed_client.post(f"{B}/devices", json={"name": "d", "adapter": "ros2", "profile_id": ok.json()["id"]})
    assert bad.status_code in (422, 503)


def test_command_requires_bound_approval_then_executes(authed_client: Any, as_user: Any, make_ctx: Any,
                                                       owner_ctx: Any) -> None:
    c = authed_client
    d = mkdev(c)
    url = f"{B}/devices/{d['id']}/commands"
    body = {"action": "move_joint", "params": {"joint": 0, "angle_deg": 30}}
    r = c.post(url, json=body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    aid = r.json()["error"]["details"]["approval_id"]
    # retry does not duplicate the log row
    assert c.post(url, json=body).status_code == 409
    log = c.get(url).json()["items"]
    assert len(log) == 1 and log[0]["status"] == "pending_approval" and log[0]["risk_level"] == "high"
    # self-approval refused
    assert c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 403
    # approval bound to exact params: different params -> a NEW approval request, not allowed
    other = c.post(url, json={"action": "move_joint", "params": {"joint": 0, "angle_deg": 31}})
    assert other.status_code == 409 and other.json()["error"]["details"]["approval_id"] != aid
    approve(c, as_user, make_ctx, owner_ctx, aid)
    ok = c.post(url, json={**body, "approval_id": aid})
    assert ok.status_code == 201, ok.text
    j = ok.json()
    assert j["status"] == "executed" and j["simulated"] is True and j["result"]["simulated"] is True
    assert j["approval_id"] == aid
    s = c.get(f"{B}/devices/{d['id']}/state")
    assert s.status_code == 200, s.text
    assert s.json()["state"]["joints_deg"][0] == 30.0
    # single use: replay needs a fresh approval
    assert c.post(url, json=body).status_code == 409
    done = c.get(url, params={"status": "executed"}).json()["items"]
    assert len(done) == 1 and done[0]["id"] == j["id"]
    assert c.get(url, params={"status": "bogus"}).status_code == 422


def test_wrong_approval_id_forbidden(authed_client: Any) -> None:
    d = mkdev(authed_client)
    r = authed_client.post(f"{B}/devices/{d['id']}/commands", json={
        "action": "gripper", "params": {"state": "closed"}, "approval_id": str(uuid.uuid4())})
    assert r.status_code == 403


def test_limits_enforced_before_approval(authed_client: Any) -> None:
    c = authed_client
    p = c.post(f"{B}/profiles", json={"name": "tight", "adapter": "simulated_arm",
                                      "limits": {"joint_range_deg": [-45, 45]}}).json()
    d = mkdev(c, profile_id=p["id"])
    r = c.post(f"{B}/devices/{d['id']}/commands", json={"action": "move_joint", "params": {"joint": 0, "angle_deg": 60}})
    assert r.status_code == 201 and r.json()["status"] == "rejected" and "outside joint range" in r.json()["error"]
    r = c.post(f"{B}/devices/{d['id']}/commands", json={"action": "fly"})
    assert r.json()["status"] == "rejected"
    r = c.post(f"{B}/devices/{d['id']}/commands", json={"action": "move_to", "params": {"x": 5, "y": 5}})
    assert r.json()["status"] == "rejected"
    sec = c.get("/api/v1/security/approvals").json()
    assert sec["items"] == []  # no approval was even requested


def test_move_to_gripper_release_uses_sim_core(authed_client: Any, as_user: Any, make_ctx: Any, owner_ctx: Any) -> None:
    c = authed_client
    d = mkdev(c)
    url = f"{B}/devices/{d['id']}/commands"

    def run(action: str, params: dict[str, Any]) -> dict[str, Any]:
        body = {"action": action, "params": params}
        r = c.post(url, json=body)
        assert r.status_code == 409, r.text
        approve(c, as_user, make_ctx, owner_ctx, r.json()["error"]["details"]["approval_id"])
        r = c.post(url, json=body)
        assert r.status_code == 201, r.text
        return r.json()

    m = run("move_to", {"x": 0.3, "y": 0.4})
    assert m["status"] == "executed"
    ee = m["result"]["end_effector"]
    assert abs(ee["x"] - 0.3) < 1e-3 and abs(ee["y"] - 0.4) < 1e-3
    assert run("gripper", {"state": "closed"})["status"] == "executed"
    rel = run("release", {})
    drop = rel["result"]["drop"]
    assert drop["engine"].startswith("sim_core") and drop["fall_time_s"] == pytest.approx((2 * 0.4 / 9.81) ** 0.5, rel=1e-3)
    st = run("stop", {})
    assert st["status"] == "executed"
    rej = c.post(url, json={"action": "move_joint", "params": {"joint": 1, "angle_deg": 10}})
    assert rej.json()["status"] == "rejected" and "stopped" in rej.json()["error"]


def test_stop_engaged_blocks_and_logs(authed_client: Any) -> None:
    c = authed_client
    d = mkdev(c)
    assert c.post("/api/v1/security/stop", json={"scope": "all", "reason": "test stop"}).status_code == 200
    r = c.post(f"{B}/devices/{d['id']}/commands", json={"action": "stop"})
    assert r.status_code >= 400 and r.json()["error"]["code"] != "approval_required"
    assert c.get(f"{B}/devices/{d['id']}/commands").json()["items"][0]["status"] == "rejected"


def test_rbac_and_tenant_isolation(authed_client: Any, as_user: Any, make_ctx: Any, owner_ctx: Any) -> None:
    d = mkdev(authed_client)
    url = f"{B}/devices/{d['id']}/commands"
    as_user(make_ctx(["operator"]))  # manage but not actuate
    assert authed_client.get(f"{B}/devices").status_code == 200
    assert authed_client.post(url, json={"action": "stop"}).status_code == 403
    as_user(make_ctx(["viewer"]))
    assert authed_client.get(f"{B}/devices").status_code == 403
    assert authed_client.post(f"{B}/devices", json={"name": "x", "adapter": "simulated_arm"}).status_code == 403
    as_user(make_ctx(["owner"], tenant_id=uuid.uuid4()))
    assert authed_client.get(f"{B}/devices").json() == []
    assert authed_client.get(f"{B}/devices/{d['id']}").status_code == 404
    assert authed_client.get(url).status_code == 404
    assert authed_client.post(url, json={"action": "stop"}).status_code == 404
    assert authed_client.delete(f"{B}/devices/{d['id']}").status_code == 404
    as_user(owner_ctx)
    assert authed_client.get(f"{B}/devices/{d['id']}").status_code == 200


def test_unauthenticated(client: Any) -> None:
    assert client.get(f"{B}/adapters").status_code == 401


def test_adapter_units() -> None:
    a = SimulatedArm()
    st = a.connect({})
    with pytest.raises(ValueError):
        a.check(st, "move_joint", {"joint": 0, "angle_deg": 200}, {})
    with pytest.raises(ValueError):
        a.check(st, "gripper", {"state": "ajar"}, {})
    ns, res = a.execute(st, "move_joint", {"joint": 1, "angle_deg": 45}, {})
    assert ns["joints_deg"] == [0.0, 45.0] and res["simulated"] and st["joints_deg"] == [0.0, 0.0]
    u = UnavailableAdapter("x", "d", "no hw")
    assert u.availability().value == "unavailable"
    with pytest.raises(Exception, match="unavailable"):
        u.execute({}, "stop", {}, {})
    assert params_hash({"a": 1, "b": 2}) == params_hash({"b": 2, "a": 1})


def test_audit_and_overview(authed_client: Any) -> None:
    mkdev(authed_client)
    ev = authed_client.get("/api/v1/audit/events", params={"limit": 50}).json()
    items = ev["items"] if isinstance(ev, dict) else ev
    assert any(e["action"] == "robotics.device.create" for e in items)
