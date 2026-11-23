"""Robotics actuation approvals (simulated adapter only) and training/model-registry promotion controls.

Nothing here touches hardware or a GPU: the only executable adapter is the computed `simulated_arm` model; real
adapters (ros2/serial) report `unavailable`. Training uses the real numpy trainer on bundled demo data."""

from __future__ import annotations

import ast
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from aurora.clock import set_clock, utcnow
from aurora.config import Settings
from aurora.contracts.common import AuthContext
from aurora.contracts.protocols import PLUGIN_ROBOTICS_ADAPTER
from aurora.registry import list_plugins
from aurora.tasks import kinds
from aurora.training import service as training_service
from aurora.training.task_kinds import KINDS
from fastapi.testclient import TestClient

from .conftest import P, err_code, file_db_settings

Make = Callable[..., AuthContext]
R = f"{P}/robotics"
T = f"{P}/training"


@pytest.fixture
def settings(tmp_path: Any) -> Settings:
    """Training jobs run on the task-engine worker thread: file-backed SQLite (see conftest.file_db_settings)."""
    return file_db_settings(tmp_path)


@pytest.fixture(autouse=True)
def _clock_reset() -> Iterator[None]:
    yield
    set_clock(None)


# ======================================================================================= robotics
class Crew:
    def __init__(self, make_ctx: Make) -> None:
        self.manager = make_ctx(["operator"])  # robotics:manage, NOT actuate
        self.actuator = make_ctx(["admin"])  # robotics:actuate (catalogue-wide role)
        self.approver = make_ctx(["operator"])  # security:approve, a different human
        self.approver2 = make_ctx(["operator"])


@pytest.fixture
def crew(make_ctx: Make) -> Crew:
    return Crew(make_ctx)


@pytest.fixture
def arm(actor, crew: Crew) -> str:
    r = actor(crew.manager).post(f"{R}/devices", json={"name": "arm", "adapter": "simulated_arm"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _state(actor, crew: Crew, dev: str) -> dict[str, Any]:
    return dict(actor(crew.actuator).get(f"{R}/devices/{dev}/state").json()["state"])


def _cmd(actor, who: AuthContext, dev: str, action: str = "move_joint", params: dict[str, Any] | None = None,
         approval_id: str | None = None) -> Any:
    body: dict[str, Any] = {"action": action, "params": params if params is not None else {"joint": 0, "angle_deg": 10}}
    if approval_id:
        body["approval_id"] = approval_id
    return actor(who).post(f"{R}/devices/{dev}/commands", json=body)


def _needs_approval(r) -> str:  # noqa: ANN001
    assert r.status_code == 409 and err_code(r) == "approval_required", r.text
    return str(r.json()["error"]["details"]["approval_id"])


def _approve(actor, who: AuthContext, aid: str) -> Any:
    return actor(who).post(f"{P}/security/approvals/{aid}/decide", json={"decision": "approve"})


def test_adapters_are_honest_real_hardware_is_unavailable_and_sim_is_labelled(actor, crew: Crew) -> None:
    adapters = {a["name"]: a for a in actor(crew.manager).get(f"{R}/adapters").json()}
    assert adapters["simulated_arm"]["kind"] == "simulated" and adapters["simulated_arm"]["availability"] == "simulation"
    for real in ("ros2", "serial"):
        assert adapters[real]["kind"] == "real" and adapters[real]["availability"] == "unavailable"
        r = actor(crew.manager).post(f"{R}/devices", json={"name": "hw", "adapter": real, "connection": {"port": "/dev/x"}})
        assert r.status_code == 503 and err_code(r) == "unavailable"
    assert set(list_plugins(PLUGIN_ROBOTICS_ADAPTER)) == {"simulated_arm", "ros2", "serial"}


@pytest.mark.parametrize("role", ["viewer", "analyst", "operator"])
def test_actuation_needs_robotics_actuate_which_only_admin_owner_hold(actor, make_ctx: Make, crew: Crew, arm: str,
                                                                      role: str) -> None:
    r = _cmd(actor, make_ctx([role]), arm)
    assert r.status_code == 403 and err_code(r) == "permission_denied"
    assert _state(actor, crew, arm)["joints_deg"] == [0.0, 0.0]


@pytest.mark.parametrize("action,params", [
    ("move_joint", {"joint": 0, "angle_deg": 10}), ("move_to", {"x": 0.6, "y": 0.2}), ("gripper", {"state": "closed"}),
    ("release", {}), ("stop", {}), ("resume", {})])
def test_every_actuation_command_is_high_risk_and_waits_for_approval(actor, crew: Crew, arm: str, action: str,
                                                                     params: dict[str, Any]) -> None:
    before = _state(actor, crew, arm)
    aid = _needs_approval(_cmd(actor, crew.actuator, arm, action, params))
    assert _state(actor, crew, arm) == before, "state changed before approval"
    log = actor(crew.actuator).get(f"{R}/devices/{arm}/commands").json()["items"]
    assert log[0]["status"] == "pending_approval" and log[0]["risk_level"] == "high" and log[0]["approval_id"] == aid
    assert log[0]["simulated"] is True


def test_requester_cannot_self_approve_and_client_flags_do_not_grant_anything(actor, crew: Crew, arm: str) -> None:
    aid = _needs_approval(_cmd(actor, crew.actuator, arm))
    assert _approve(actor, crew.actuator, aid).status_code == 403
    for extra in ({"approved": True}, {"bypass_approval": True}, {"risk_level": "low"}, {"decision": "allow"}):
        r = actor(crew.actuator).post(f"{R}/devices/{arm}/commands",
                                      json={"action": "move_joint", "params": {"joint": 0, "angle_deg": 10}, **extra})
        assert r.status_code == 422, extra
    r = _cmd(actor, crew.actuator, arm, params={"joint": 0, "angle_deg": 10, "approved": True})
    assert r.status_code == 201 and r.json()["status"] == "rejected"  # unexpected params are rejected before approval
    assert _state(actor, crew, arm)["joints_deg"] == [0.0, 0.0]


def test_approval_is_bound_to_exact_params_device_action_user_and_is_single_use(actor, crew: Crew, arm: str) -> None:
    other = actor(crew.manager).post(f"{R}/devices", json={"name": "arm2", "adapter": "simulated_arm"}).json()["id"]
    aid = _needs_approval(_cmd(actor, crew.actuator, arm))
    assert _approve(actor, crew.approver, aid).status_code == 200
    s0 = _state(actor, crew, arm)
    # different params, device, action, or another human spending it: none executes
    for who, dev, action, params in (
            (crew.actuator, arm, "move_joint", {"joint": 0, "angle_deg": 20}),
            (crew.actuator, arm, "move_joint", {"joint": 1, "angle_deg": 10}),
            (crew.actuator, other, "move_joint", {"joint": 0, "angle_deg": 10}),
            (crew.actuator, arm, "gripper", {"state": "closed"}),
            (crew.approver2, arm, "move_joint", {"joint": 0, "angle_deg": 10})):
        r = _cmd(actor, who, dev, action, params, approval_id=aid)
        assert r.status_code in (403, 409), (dev, action, params, r.status_code, r.text)
        assert r.json().get("status") != "executed"
    assert _state(actor, crew, arm) == s0 and _state(actor, crew, other)["joints_deg"] == [0.0, 0.0]
    ok = _cmd(actor, crew.actuator, arm, approval_id=aid)
    assert ok.status_code == 201 and ok.json()["status"] == "executed" and ok.json()["simulated"] is True
    assert "SIMULATION" in ok.json()["result"]["label"]
    again = _cmd(actor, crew.actuator, arm, approval_id=aid)
    assert again.status_code in (403, 409) and _state(actor, crew, arm)["joints_deg"] == [10.0, 0.0]


def test_foreign_action_approval_cannot_actuate(actor, crew: Crew, arm: str) -> None:
    r = actor(crew.actuator).post(f"{P}/security/evaluate", json={"action": "memory.purge", "resource": "x"})
    aid = r.json()["approval_id"]
    assert _approve(actor, crew.approver, aid).status_code == 200
    r = _cmd(actor, crew.actuator, arm, approval_id=aid)
    assert r.status_code in (403, 409) and _state(actor, crew, arm)["joints_deg"] == [0.0, 0.0]


def test_expired_approval_cannot_actuate(actor, crew: Crew, arm: str) -> None:
    aid = _needs_approval(_cmd(actor, crew.actuator, arm))
    assert _approve(actor, crew.approver, aid).status_code == 200
    now = utcnow()
    set_clock(lambda: now + timedelta(hours=24, minutes=5))
    r = _cmd(actor, crew.actuator, arm, approval_id=aid)
    assert r.status_code in (403, 409), r.text  # the stale approval id is refused; a NEW approval is required
    assert r.json().get("status") != "executed"
    assert _state(actor, crew, arm)["joints_deg"] == [0.0, 0.0]


def test_limits_are_enforced_before_any_approval_is_even_requested(actor, crew: Crew, arm: str) -> None:
    pending_before = actor(crew.approver).get(f"{P}/security/approvals", params={"status": "pending"}).json()["items"]
    for action, params in (("move_joint", {"joint": 0, "angle_deg": 500}), ("move_joint", {"joint": 7, "angle_deg": 1}),
                           ("move_joint", {"joint": 0, "angle_deg": float("1e308")}),
                           ("move_joint", {"joint": True, "angle_deg": 1}), ("move_joint", {"joint": 0, "angle_deg": "10"}),
                           ("move_to", {"x": 9.0, "y": 9.0}), ("move_to", {"x": 0.1}), ("gripper", {"state": "crush"}),
                           ("teleport", {})):
        r = _cmd(actor, crew.actuator, arm, action, params)
        assert r.status_code == 201 and r.json()["status"] == "rejected", (action, params, r.text)
    pending_after = actor(crew.approver).get(f"{P}/security/approvals", params={"status": "pending"}).json()["items"]
    assert len(pending_after) == len(pending_before), "out-of-limit commands created approval requests"


def test_profile_limits_cannot_be_exceeded_even_with_approval(actor, crew: Crew) -> None:
    p = actor(crew.manager).post(f"{R}/profiles", json={"name": "tight", "adapter": "simulated_arm",
                                                        "limits": {"joint_range_deg": [-5, 5]}})
    assert p.status_code == 201, p.text
    dev = actor(crew.manager).post(f"{R}/devices", json={"name": "t", "adapter": "simulated_arm",
                                                         "profile_id": p.json()["id"]}).json()["id"]
    r = _cmd(actor, crew.actuator, dev, params={"joint": 0, "angle_deg": 30})
    assert r.status_code == 201 and r.json()["status"] == "rejected"
    for bad in ({"joint_range_deg": [10, -10]}, {"max_joint_step_deg": 1e9}, {"unknown": 1},
                {"workspace": {"x": [0, 1]}}, {"joint_range_deg": ["a", "b"]}):
        assert actor(crew.manager).post(f"{R}/profiles", json={"name": "bad", "adapter": "simulated_arm",
                                                               "limits": bad}).status_code == 422, bad


def test_stop_switch_blocks_actuation_even_with_a_valid_approval(actor, crew: Crew, arm: str) -> None:
    aid = _needs_approval(_cmd(actor, crew.actuator, arm))
    assert _approve(actor, crew.approver, aid).status_code == 200
    assert actor(crew.approver).post(f"{P}/security/stop", json={"scope": "all", "reason": "drill"}).status_code == 200
    r = _cmd(actor, crew.actuator, arm, approval_id=aid)
    assert r.status_code == 423
    assert actor(crew.approver).post(f"{P}/security/stop/release").status_code == 200
    assert _state(actor, crew, arm)["joints_deg"] == [0.0, 0.0]


def test_robotics_is_tenant_isolated_and_every_attempt_is_audited(actor, crew: Crew, arm: str, ctx_b: AuthContext,
                                                                  make_ctx: Make) -> None:
    aid = _needs_approval(_cmd(actor, crew.actuator, arm))
    assert _approve(actor, crew.approver, aid).status_code == 200
    foreign_admin = make_ctx(["admin"], tenant_id=ctx_b.tenant_id)
    assert _cmd(actor, foreign_admin, arm, approval_id=aid).status_code == 404
    c = actor(foreign_admin)
    assert c.get(f"{R}/devices").json() == [] and c.get(f"{R}/devices/{arm}/state").status_code == 404
    assert c.delete(f"{R}/devices/{arm}").status_code == 404
    assert _cmd(actor, crew.actuator, arm, approval_id=aid).status_code == 201
    ev = actor(crew.actuator).get(f"{P}/audit/events", params={"limit": 200}).json()["items"]
    actions = {e["action"] for e in ev}
    assert {"robotics.device.create", "robotics.command.pending_approval", "robotics.command.executed"} <= actions
    cmd_events = [e for e in ev if e["action"].startswith("robotics.command.")]
    assert all("params_sha256" in e["details"] for e in cmd_events)


def test_robotics_audit_does_not_store_raw_params_secrets(actor, crew: Crew, arm: str) -> None:
    _cmd(actor, crew.actuator, arm, params={"joint": 0, "angle_deg": 10})
    ev = actor(crew.actuator).get(f"{P}/audit/events", params={"action": "robotics.command.pending_approval"}).json()
    assert ev["items"] and all("angle_deg" not in str(e["details"]) for e in ev["items"])


# ======================================================================================= training
@pytest.fixture(autouse=True)
def _training_kinds() -> Iterator[None]:
    for k in KINDS:
        kinds.register_task_kind(kinds.TaskKind(kind=k.kind, handler=k.handler, description=k.description,
                                                input_schema=k.input_schema, risk_level=k.risk_level,
                                                maturity=k.maturity, input_model=k.input_model))
    yield
    for k in KINDS:
        kinds.unregister_task_kind(k.kind)


def _dataset(c: TestClient, **kw: Any) -> dict[str, Any]:
    body = {"name": "demo", "items": training_service.bundled_demo_items(), "source": "authored for Aurora tests",
            "license": "CC0-1.0", **kw}
    r = c.post(f"{T}/datasets", json=body)
    assert r.status_code == 201, r.text
    d = r.json()
    if d["status"] == "valid":
        s = c.post(f"{T}/datasets/{d['id']}/split", json={"seed": 1})
        assert s.status_code == 200, s.text
        d = s.json()
    return d


def _train(c: TestClient, dsid: str, name: str = "intent") -> dict[str, Any]:
    r = c.post(f"{T}/jobs", json={"name": name, "dataset_id": dsid, "config": {"epochs": 20}})
    assert r.status_code == 202, r.text
    end = time.time() + 40
    while time.time() < end:
        j = c.get(f"{T}/jobs/{r.json()['id']}").json()
        if j["state"] in ("succeeded", "failed", "cancelled"):
            assert j["state"] == "succeeded", j
            return dict(j)
        time.sleep(0.1)
    raise AssertionError("training job did not finish")


@pytest.fixture
def trainer_ctx(make_ctx: Make) -> AuthContext:
    return make_ctx(["operator"])  # training:run + training:manage + security:approve


@pytest.fixture
def trained(actor, trainer_ctx: AuthContext) -> dict[str, Any]:
    c = actor(trainer_ctx)
    ds = _dataset(c)
    j1, j2 = _train(c, ds["id"]), _train(c, ds["id"])
    return {"c": c, "ds": ds, "v1": j1["model_id"], "v2": j2["model_id"]}


def test_training_produces_candidates_only_and_touches_no_gateway_or_release_state(
        actor, trainer_ctx: AuthContext, make_ctx: Make) -> None:
    c = actor(trainer_ctx)
    gw_before = (c.get(f"{P}/models").json(), c.get(f"{P}/routing/policy").json())
    cfg_before = actor(make_ctx(["admin"])).get(f"{P}/evolution/config").json()
    j = _train(c, _dataset(c)["id"])
    m = c.get(f"{T}/models/{j['model_id']}").json()
    assert m["stage"] == "candidate" and m["version"] == 1
    assert c.get(f"{T}/models", params={"stage": "active"}).json()["items"] == []
    assert (c.get(f"{P}/models").json(), c.get(f"{P}/routing/policy").json()) == gw_before
    assert actor(make_ctx(["admin"])).get(f"{P}/evolution/config").json() == cfg_before == []


def test_training_code_never_imports_runtime_surfaces_that_could_deploy() -> None:
    root = Path(training_service.__file__).parent
    banned = ("gateway", "sandbox", "evo_release", "evo_pipeline", "agent_", "robotics", "tools", "subprocess", "socket")
    for f in root.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            for n in names:
                assert not any(b in n for b in banned), (f.name, n)


def test_model_cannot_be_activated_without_validation_regression_and_bound_approval(
        actor, trained: dict[str, Any], make_ctx: Make) -> None:
    c, v1 = trained["c"], trained["v1"]
    assert c.post(f"{T}/models/{v1}/stage", json={"stage": "active"}).status_code == 409  # candidate -> active illegal
    assert c.post(f"{T}/models/{v1}/stage", json={"stage": "validated"}).status_code == 409  # no regression test yet
    assert c.get(f"{T}/models/{v1}").json()["stage"] == "candidate"


def _validate(c: TestClient, mid: str) -> None:
    c.post(f"{T}/models/{mid}/regression-test")
    r = c.post(f"{T}/models/{mid}/stage", json={"stage": "validated"})
    assert r.status_code == 200, r.text


def test_promotion_needs_second_human_bound_single_use_and_unexpired_approval(
        actor, trained: dict[str, Any], make_ctx: Make, trainer_ctx: AuthContext) -> None:
    c, v1, v2 = trained["c"], trained["v1"], trained["v2"]
    _validate(c, v1)
    _validate(c, v2)
    approver = make_ctx(["operator"])
    r = c.post(f"{T}/models/{v1}/stage", json={"stage": "active"})
    aid = _needs_approval(r)
    assert _approve(actor, trainer_ctx, aid).status_code == 403  # self-approval
    assert _approve(actor, make_ctx(["analyst"]), aid).status_code == 403  # no security:approve
    assert _approve(actor, approver, aid).status_code == 200
    c = actor(trainer_ctx)
    assert c.post(f"{T}/models/{v2}/stage", json={"stage": "active", "approval_id": aid}).status_code == 403  # other model
    assert actor(make_ctx(["operator"])).post(f"{T}/models/{v1}/stage",
                                              json={"stage": "active", "approval_id": aid}).status_code in (403, 404)
    c = actor(trainer_ctx)
    r = c.post(f"{T}/models/{v1}/rollback", json={"stage": "active", "approval_id": aid})  # rollback ctx differs
    assert r.status_code in (403, 409)
    assert c.get(f"{T}/models/{v1}").json()["stage"] == "validated"
    ok = c.post(f"{T}/models/{v1}/stage", json={"stage": "active", "approval_id": aid})
    assert ok.status_code == 200 and ok.json()["stage"] == "active"
    again = c.post(f"{T}/models/{v2}/stage", json={"stage": "active", "approval_id": aid})
    assert again.status_code in (403, 409) and c.get(f"{T}/models/{v2}").json()["stage"] == "validated"


def test_expired_approval_cannot_promote(actor, trained: dict[str, Any], make_ctx: Make, trainer_ctx: AuthContext) -> None:
    c, v1 = trained["c"], trained["v1"]
    _validate(c, v1)
    aid = _needs_approval(c.post(f"{T}/models/{v1}/stage", json={"stage": "active"}))
    assert _approve(actor, make_ctx(["operator"]), aid).status_code == 200
    now = utcnow()
    set_clock(lambda: now + timedelta(hours=25))
    r = actor(trainer_ctx).post(f"{T}/models/{v1}/stage", json={"stage": "active", "approval_id": aid})
    assert r.status_code in (403, 409) and actor(trainer_ctx).get(f"{T}/models/{v1}").json()["stage"] == "validated"


def test_rollback_is_also_gated_and_model_stage_mutations_are_audited(
        actor, trained: dict[str, Any], make_ctx: Make, trainer_ctx: AuthContext) -> None:
    c, v1, v2 = trained["c"], trained["v1"], trained["v2"]
    _validate(c, v1)
    aid = _needs_approval(c.post(f"{T}/models/{v1}/stage", json={"stage": "active"}))
    _approve(actor, make_ctx(["operator"]), aid)
    c = actor(trainer_ctx)
    assert c.post(f"{T}/models/{v1}/stage", json={"stage": "active", "approval_id": aid}).status_code == 200
    _validate(c, v2)
    aid2 = _needs_approval(c.post(f"{T}/models/{v2}/stage", json={"stage": "active"}))
    _approve(actor, make_ctx(["operator"]), aid2)
    c = actor(trainer_ctx)
    assert c.post(f"{T}/models/{v2}/stage", json={"stage": "active", "approval_id": aid2}).status_code == 200
    _needs_approval(c.post(f"{T}/models/{v1}/rollback", json={"stage": "active"}))  # rollback needs a NEW approval
    assert c.get(f"{T}/models/{v2}").json()["stage"] == "active"
    actions = {e["action"] for e in c.get(f"{P}/audit/events", params={"limit": 200}).json()["items"]}
    assert {"training.model.stage", "training.job.create", "training.dataset.create"} <= actions


@pytest.mark.parametrize("role", ["viewer", "analyst"])
def test_training_mutations_need_training_run_or_manage(actor, make_ctx: Make, trained: dict[str, Any], role: str) -> None:
    c = actor(make_ctx([role]))
    v1 = trained["v1"]
    expected = {"viewer": 403, "analyst": 403}[role]
    assert c.post(f"{T}/models/{v1}/stage", json={"stage": "retired"}).status_code == expected
    assert c.post(f"{T}/models/{v1}/regression-test").status_code == expected
    assert c.post(f"{T}/jobs", json={"name": "x", "dataset_id": trained["ds"]["id"]}).status_code == 403


def test_training_inputs_are_validated_and_unavailable_trainers_are_honest(actor, trainer_ctx: AuthContext) -> None:
    c = actor(trainer_ctx)
    bad = c.post(f"{T}/datasets", json={"name": "x", "items": training_service.bundled_demo_items(),
                                         "source": "s", "license": "unknown"})
    assert bad.status_code == 201 and bad.json()["status"] == "invalid"
    r = c.post(f"{T}/jobs", json={"name": "j", "dataset_id": bad.json()["id"]})
    assert r.status_code == 422
    unsplit = c.post(f"{T}/datasets", json={"name": "y", "items": training_service.bundled_demo_items(),
                                            "source": "s", "license": "CC0-1.0"}).json()
    assert c.post(f"{T}/jobs", json={"name": "j", "dataset_id": unsplit["id"]}).status_code == 422
    ds = _dataset(c)
    r = c.post(f"{T}/jobs", json={"name": "j", "dataset_id": ds["id"], "trainer": "gpu_transformer_finetune"})
    assert r.status_code == 503 and err_code(r) == "unavailable"  # no GPU: honest, not simulated
    for cfg in ({"epochs": 10**9}, {"lr": -1}, {"unknown": 1}, {"epochs": "many"}):
        assert c.post(f"{T}/jobs", json={"name": "j", "dataset_id": ds["id"], "config": cfg}).status_code == 422, cfg


def test_training_is_tenant_isolated(actor, trained: dict[str, Any], ctx_b: AuthContext) -> None:
    c = actor(ctx_b)
    assert c.get(f"{T}/datasets").json()["items"] == [] and c.get(f"{T}/models").json()["items"] == []
    for path in (f"datasets/{trained['ds']['id']}", f"models/{trained['v1']}"):
        assert c.get(f"{T}/{path}").status_code == 404
    assert c.post(f"{T}/models/{trained['v1']}/stage", json={"stage": "retired"}).status_code == 404
    assert c.post(f"{T}/jobs", json={"name": "j", "dataset_id": trained["ds"]["id"]}).status_code in (404, 422)
    assert actor(ctx_b).post(f"{T}/models/{trained['v1']}/rollback", json={"stage": "active"}).status_code == 404


def test_model_bytes_are_serialised_without_pickle(app, trained: dict[str, Any]) -> None:
    """Registry blobs are npz (no pickle): loading a stored model can never execute code."""
    import io

    import numpy as np
    from aurora.db import session_scope
    from aurora.training.models import TrainingModelVersion
    with session_scope(app.state.session_factory) as s:
        m = s.get(TrainingModelVersion, uuid.UUID(trained["v1"]))
        data = training_service.load_model_bytes(s, m)
    with np.load(io.BytesIO(data), allow_pickle=False) as z:
        assert z.files
