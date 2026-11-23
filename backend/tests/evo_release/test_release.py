from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from aurora.audit import service as audit
from aurora.clock import utcnow
from aurora.contracts.agent_registry import AgentConfig, AgentCreate
from aurora.contracts.common import AuthContext
from aurora.contracts.evo_release import FORBIDDEN_TARGET_PREFIXES, ConfigTarget
from aurora.contracts.gateway import RoutingPolicyUpdate
from aurora.errors import Forbidden
from aurora.evo_release import service
from aurora.evo_release.targets import TARGETS, check_not_forbidden, resolve_target
from aurora.gateway_routing import service as routing
from aurora.gateway_routing.models import UsageRow
from sqlalchemy.orm import Session

API = "/api/v1/evolution"


def _create(client, p, approval_id, stages=None):  # noqa: ANN001, ANN202
    body = {"proposal_id": str(p.id), "approval_id": str(approval_id)}
    if stages:
        body["stages"] = stages
    return client.post(f"{API}/releases", json=body)


def _usage(db: Session, tenant, n: int, ok_ratio: float, at, latency=100.0):  # noqa: ANN001, ANN202
    for i in range(n):
        db.add(UsageRow(tenant_id=tenant, created_at=at, ok=i < n * ok_ratio, latency_ms=latency, cost_usd=0.001,
                        model_name="m", simulated=True))
    db.commit()


# ---------------------------------------------------------------- full lifecycle (routing policy)
def test_routing_staged_release_and_manual_rollback(authed_client, as_user, db, releaser, make_proposal, approve, tenant_a):  # noqa: ANN001
    as_user(releaser)
    before = routing.get_policy(db, releaser).strategy.value
    p = make_proposal("routing.policy", "routing", {"strategy": "cost"})
    r = _create(authed_client, p, approve(p))
    assert r.status_code == 201, r.text
    rel = r.json()
    assert rel["status"] == "staged" and rel["stages"] == [10, 50, 100] and rel["config_version"] == 2
    assert rel["previous_version"] == 1
    # canary: not applied to the underlying policy yet; reader serves by traffic fraction
    db.expire_all()
    assert routing.get_policy(db, releaser).strategy.value == before
    reader = service.ActiveConfigReaderImpl()
    service._rng = lambda: 0.05  # inside the 10% canary
    assert reader.get(db, tenant_a, ConfigTarget.routing_policy, "routing.policy") == {"strategy": "cost"}
    service._rng = lambda: 0.95
    assert reader.get(db, tenant_a, ConfigTarget.routing_policy, "routing.policy")["strategy"] == before
    # advance to 50 then 100 (applied)
    a = authed_client.post(f"{API}/releases/{rel['id']}/advance", json={})
    assert a.status_code == 200 and a.json()["current_stage_index"] == 1 and a.json()["status"] == "staged"
    a = authed_client.post(f"{API}/releases/{rel['id']}/advance", json={})
    assert a.json()["status"] == "active"
    db.expire_all()
    assert routing.get_policy(db, releaser).strategy.value == "cost"
    cfg = authed_client.get(f"{API}/config").json()
    assert [c["version"] for c in cfg if c["target"] == "routing_policy"] == [2]
    # manual rollback restores the previous version
    rb = authed_client.post(f"{API}/releases/{rel['id']}/rollback", json={"reason": "operator decision"})
    assert rb.status_code == 200 and rb.json()["status"] == "rolled_back" and rb.json()["auto_rolled_back"] is False
    db.expire_all()
    assert routing.get_policy(db, releaser).strategy.value == before
    cfg = authed_client.get(f"{API}/config").json()
    assert [c["version"] for c in cfg if c["target"] == "routing_policy"] == [1]
    hist = authed_client.get(f"{API}/config/history?target=routing_policy").json()["items"]
    assert {h["version"] for h in hist} == {1, 2}
    ev = [e["event"] for e in authed_client.get(f"{API}/releases/{rel['id']}/events").json()]
    assert ev[0] == "staged" and "advanced" in ev and ev[-1] == "rolled_back"
    assert authed_client.get(f"{API}/releases?status=rolled_back").json()["items"][0]["id"] == rel["id"]
    # audit trail
    actions = {e.action for e in audit.query_events(db, tenant_a, limit=200)[0]} if hasattr(audit, "query_events") else set()
    assert {"evolution.release", "evolution.rollback"} <= actions
    # terminal release cannot be rolled back/advanced again
    assert authed_client.post(f"{API}/releases/{rel['id']}/advance", json={}).status_code == 409
    assert authed_client.post(f"{API}/releases/{rel['id']}/rollback", json={"reason": "again"}).status_code == 409


def test_agent_prompt_release_versions_agent_and_rolls_back(authed_client, as_user, db, releaser, make_proposal, approve):  # noqa: ANN001
    as_user(releaser)
    from aurora.agent_registry import service as agents

    a = agents.create_agent(db, releaser, AgentCreate(key="helper", name="H", scopes=["memory.read"],
                                                      config=AgentConfig(system_prompt="old prompt")))
    db.commit()
    p = make_proposal("agent:helper.system_prompt", "prompt", {"system_prompt": "You are a careful helper."})
    r = _create(authed_client, p, approve(p), stages=[100])
    assert r.status_code == 201 and r.json()["status"] == "active"
    db.expire_all()
    cur = agents.get_agent(db, releaser, a.id)
    assert cur.config.system_prompt == "You are a careful helper." and cur.version == a.version + 1
    assert service.ActiveConfigReaderImpl().get(db, releaser.tenant_id, ConfigTarget.agent_prompt,
                                                "agent:helper.system_prompt") == {"system_prompt": "You are a careful helper."}
    rb = authed_client.post(f"{API}/releases/{r.json()['id']}/rollback", json={"reason": "bad outputs"})
    assert rb.json()["status"] == "rolled_back"
    db.expire_all()
    assert agents.get_agent(db, releaser, a.id).config.system_prompt == "old prompt"


def test_unknown_agent_and_blocked_prompt_rejected(authed_client, as_user, releaser, make_proposal, approve, db):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("agent:ghost.system_prompt", "prompt", {"system_prompt": "x"})
    assert _create(authed_client, p, approve(p)).status_code == 422


# ---------------------------------------------------------------- forbidden targets
@pytest.mark.parametrize("key", ["security.policies", "policy.evolution", "policies.x", "rbac.roles", "permissions.grant",
                                 "approval.required", "stop.engage", "audit.chain", "auth.jwt", "core_auth.users",
                                 "evo_release.self", "evo_pipeline.gates", "SECURITY.policies"])
def test_forbidden_keys_refused_everywhere(key, db, releaser):  # noqa: ANN001
    assert key.lower().startswith(FORBIDDEN_TARGET_PREFIXES)
    with pytest.raises(Forbidden):
        check_not_forbidden(key)
    with pytest.raises(Forbidden):
        resolve_target(key, "config", {"x": 1})
    for t in TARGETS.values():
        assert t.validate(key, {"temperature": 0.1}) == ["forbidden target"]
        with pytest.raises(Forbidden):
            t.apply(db, releaser, key, {"temperature": 0.1})
    assert service.ActiveConfigReaderImpl().get(db, releaser.tenant_id, ConfigTarget.routing_policy, key) is None


def test_forbidden_nested_value_key_refused():
    with pytest.raises(Forbidden):
        resolve_target("routing.policy", "routing", {"strategy": "cost", "security.policies": {"x": 1}})


def test_forbidden_proposal_cannot_be_released_and_is_audited(authed_client, as_user, releaser, make_proposal, db, tenant_a):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("security.policies", "config", {"disabled": True})
    r = _create(authed_client, p, uuid.uuid4())
    assert r.status_code == 403
    assert authed_client.get(f"{API}/releases").json()["items"] == []
    events = audit.query_events(db, tenant_a, limit=50)[0]
    assert any(e.action == "evolution.release" and e.outcome == "denied" for e in events)


def test_unsupported_target_and_kind_mismatch(authed_client, as_user, releaser, make_proposal):  # noqa: ANN001
    as_user(releaser)
    for tgt, kind in (("tools.registry", "config"), ("routing.policy", "prompt")):
        p = make_proposal(tgt, kind, {"strategy": "cost"})
        assert _create(authed_client, p, uuid.uuid4()).status_code == 422


# ---------------------------------------------------------------- approval enforcement
def test_candidate_cannot_replace_production_without_approval(authed_client, as_user, releaser, make_proposal, approve, db):  # noqa: ANN001
    as_user(releaser)
    before = routing.get_policy(db, releaser).strategy.value
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    assert _create(authed_client, p, uuid.uuid4()).status_code == 404  # unknown approval
    pending = approve(p, decide=None)
    assert _create(authed_client, p, pending).status_code == 409  # not decided
    rejected = approve(p, decide="reject")
    assert _create(authed_client, p, rejected).status_code == 409
    db.expire_all()
    assert routing.get_policy(db, releaser).strategy.value == before


def test_approval_bound_to_exact_change(authed_client, as_user, releaser, make_proposal, approve, db):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    other = approve(p, change={"strategy": "quality"})  # approved a different change
    assert _create(authed_client, p, other).status_code == 403
    p2 = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    good = approve(p2)
    assert _create(authed_client, p, good).status_code == 403  # bound to another proposal


def test_approval_single_use_and_other_requester(authed_client, as_user, releaser, make_proposal, approve, make_ctx):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    ap = approve(p)
    assert _create(authed_client, p, ap, stages=[100]).status_code == 201
    assert _create(authed_client, p, ap, stages=[100]).status_code == 409  # consumed (also open release)
    as_user(make_ctx(["owner"], email="intruder@example.test"))
    assert _create(authed_client, p, ap).status_code in (403, 409)


def test_approver_must_not_be_proposer(authed_client, as_user, releaser, make_proposal, approve, proposer):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    assert _create(authed_client, p, approve(p, by=proposer)).status_code == 403


def test_proposal_must_be_approved_and_deployable(authed_client, as_user, releaser, make_proposal, approve):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"}, stage="security_review")
    assert _create(authed_client, p, approve(p)).status_code == 409
    c = make_proposal("routing.policy", "code", {"strategy": "latency"})
    assert _create(authed_client, c, uuid.uuid4()).status_code == 422
    n = make_proposal("routing.policy", "routing", {"strategy": "latency"}, deployable=False)
    assert _create(authed_client, n, approve(n)).status_code == 409


def test_one_open_release_per_target_and_bad_stages(authed_client, as_user, releaser, make_proposal, approve):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    assert _create(authed_client, p, uuid.uuid4(), stages=[50, 10, 100]).status_code == 422
    assert _create(authed_client, p, uuid.uuid4(), stages=[10, 50]).status_code == 422
    assert _create(authed_client, p, approve(p)).status_code == 201
    q = make_proposal("routing.policy", "routing", {"strategy": "quality"})
    assert _create(authed_client, q, approve(q)).status_code == 409


def test_stop_blocks_create(authed_client, as_user, releaser, make_proposal, approve, db):  # noqa: ANN001
    from aurora.contracts.security import StopIn

    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    ap = approve(p)
    security_service = __import__("aurora.security.service", fromlist=["x"])
    security_service.engage_stop(db, releaser, StopIn(reason="drill"))
    db.commit()
    r = _create(authed_client, p, ap)
    assert r.status_code == 423


# ---------------------------------------------------------------- monitoring / auto rollback
def test_monitor_insufficient_data_never_invents(authed_client, as_user, releaser, make_proposal, approve):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    rel = _create(authed_client, p, approve(p)).json()
    m = authed_client.get(f"{API}/releases/{rel['id']}/monitor").json()
    assert m["regression_detected"] is None and m["recommendation"] == "insufficient_data" and m["samples"] == 0
    assert m["baseline_metrics"]["error_rate"] is None
    assert authed_client.post(f"{API}/releases/{rel['id']}/check").json()["regression_detected"] is None
    assert authed_client.get(f"{API}/releases/{rel['id']}").json()["status"] == "staged"


def test_regression_blocks_advance_then_auto_rolls_back(authed_client, as_user, releaser, make_proposal, approve, db, tenant_a):  # noqa: ANN001
    as_user(releaser)
    _usage(db, tenant_a, 30, 1.0, utcnow() - timedelta(hours=1))  # healthy baseline (real stored records)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    rel = _create(authed_client, p, approve(p), stages=[10, 100]).json()
    _usage(db, tenant_a, 30, 0.5, utcnow() + timedelta(seconds=5))  # 50% errors after release
    m = authed_client.get(f"{API}/releases/{rel['id']}/monitor").json()
    assert m["regression_detected"] is True and m["recommendation"] == "rollback" and m["samples"] == 30
    assert authed_client.post(f"{API}/releases/{rel['id']}/advance", json={}).status_code == 409
    assert authed_client.get(f"{API}/releases/{rel['id']}").json()["status"] == "staged"
    c = authed_client.post(f"{API}/releases/{rel['id']}/check").json()
    assert c["regression_detected"] is True
    out = authed_client.get(f"{API}/releases/{rel['id']}").json()
    assert out["status"] == "rolled_back" and out["auto_rolled_back"] is True and "regression" in out["rollback_reason"]
    events = [e["event"] for e in authed_client.get(f"{API}/releases/{rel['id']}/events").json()]
    assert "regression_detected" in events and "auto_rollback" in events


def test_healthy_release_completes(authed_client, as_user, releaser, make_proposal, approve, db, tenant_a):  # noqa: ANN001
    as_user(releaser)
    _usage(db, tenant_a, 25, 1.0, utcnow() - timedelta(hours=1))
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    rel = _create(authed_client, p, approve(p), stages=[100]).json()
    _usage(db, tenant_a, 25, 1.0, utcnow() + timedelta(seconds=5))
    m = authed_client.post(f"{API}/releases/{rel['id']}/check").json()
    assert m["regression_detected"] is False and m["recommendation"] == "continue"
    assert authed_client.get(f"{API}/releases/{rel['id']}").json()["status"] == "monitoring"
    done = authed_client.post(f"{API}/releases/{rel['id']}/advance", json={}).json()
    assert done["status"] == "completed"


def test_gateway_defaults_served_via_reader_only(authed_client, as_user, releaser, make_proposal, approve, db, tenant_a):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("gateway.default_temperature", "config", {"default_temperature": 0.1})
    rel = _create(authed_client, p, approve(p), stages=[100]).json()
    assert rel["change"] == {"temperature": 0.1} and rel["target_key"] == "gateway.defaults"
    reader = service.ActiveConfigReaderImpl()
    assert reader.get(db, tenant_a, ConfigTarget.gateway_defaults, "gateway.defaults") == {"temperature": 0.1}
    authed_client.post(f"{API}/releases/{rel['id']}/rollback", json={"reason": "revert it"})
    db.expire_all()
    assert reader.get(db, tenant_a, ConfigTarget.gateway_defaults, "gateway.defaults") is None
    bad = make_proposal("gateway.defaults", "config", {"temperature": 9})
    assert _create(authed_client, bad, approve(bad)).status_code == 422


# ---------------------------------------------------------------- RBAC / tenancy
def test_rbac_and_tenant_isolation(authed_client, as_user, make_ctx, releaser, make_proposal, approve, tenant_b):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    rel = _create(authed_client, p, approve(p)).json()
    viewer: AuthContext = make_ctx(permissions={"evolution:read"})
    as_user(viewer)
    assert authed_client.get(f"{API}/releases").status_code == 200
    assert _create(authed_client, p, uuid.uuid4()).status_code == 403
    assert authed_client.post(f"{API}/releases/{rel['id']}/advance", json={}).status_code == 403
    assert authed_client.post(f"{API}/releases/{rel['id']}/rollback", json={"reason": "nope no"}).status_code == 403
    assert authed_client.post(f"{API}/releases/{rel['id']}/check").status_code == 403
    other = make_ctx(["owner"], tenant_id=tenant_b)
    as_user(other)
    assert authed_client.get(f"{API}/releases").json()["items"] == []
    for path in ("", "/monitor", "/events"):
        assert authed_client.get(f"{API}/releases/{rel['id']}{path}").status_code == 404
    assert authed_client.post(f"{API}/releases/{rel['id']}/rollback", json={"reason": "cross tenant"}).status_code == 404
    assert authed_client.get(f"{API}/config").json() == []


def test_unauthenticated_denied(client):  # noqa: ANN001
    assert client.get(f"{API}/releases").status_code in (401, 403)


def test_hooks_register_service_and_plugins(client):  # noqa: ANN001
    from aurora.registry import get_plugin, get_service

    assert isinstance(get_service("active_config"), service.ActiveConfigReaderImpl)
    assert get_plugin("config_release_target", "routing_policy") is TARGETS[ConfigTarget.routing_policy]
    _ = Callable


def test_rollback_restores_live_value_after_manual_edit_and_refuses_stale(authed_client, as_user, db, releaser, make_proposal, approve):  # noqa: ANN001
    as_user(releaser)
    p1 = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    r1 = _create(authed_client, p1, approve(p1), stages=[100]).json()
    authed_client.post(f"{API}/releases/{r1['id']}/advance", json={})
    routing.update_policy(db, releaser, RoutingPolicyUpdate(strategy="quality"))
    db.commit()
    p2 = make_proposal("routing.policy", "routing", {"strategy": "cost"})
    r2 = _create(authed_client, p2, approve(p2), stages=[100]).json()
    # older completed release can no longer be rolled back over the newer one
    assert authed_client.post(f"{API}/releases/{r1['id']}/rollback", json={"reason": "stale"}).status_code == 409
    assert authed_client.post(f"{API}/releases/{r2['id']}/rollback", json={"reason": "undo"}).status_code == 200
    db.expire_all()
    assert routing.get_policy(db, releaser).strategy == "quality"


def test_reader_does_not_shadow_after_rollback(authed_client, as_user, db, releaser, make_proposal, approve, tenant_a):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("gateway.default_temperature", "config", {"default_temperature": 0.1})
    rel = _create(authed_client, p, approve(p), stages=[100]).json()
    authed_client.post(f"{API}/releases/{rel['id']}/rollback", json={"reason": "revert it"})
    db.expire_all()
    assert service.ActiveConfigReaderImpl().get(db, tenant_a, ConfigTarget.gateway_defaults, "gateway.defaults") is None


def test_proposal_with_release_cannot_be_released_again(authed_client, as_user, releaser, make_proposal, approve):  # noqa: ANN001
    as_user(releaser)
    p = make_proposal("routing.policy", "routing", {"strategy": "latency"})
    p.release_id = uuid.uuid4()
    assert _create(authed_client, p, approve(p), stages=[100]).status_code == 409
