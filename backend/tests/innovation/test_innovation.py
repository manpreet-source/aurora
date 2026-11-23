"""innovation tests: real SQLite + real security/audit services; the sandbox is a local stub (nothing is executed)."""

from __future__ import annotations

import uuid

from aurora import registry
from aurora.audit.models import AuditEvent
from aurora.contracts.innovation import STAGE_ORDER, IdeaStage
from aurora.contracts.sandbox import RunTestSummary, SandboxRunStatus
from aurora.innovation import service as svc
from aurora.security import service as security
from aurora.security.models import SecurityApproval
from sqlalchemy import select

B = "/api/v1/innovation"
IDEA = {"title": "Self-cooling battery pack", "description": "Phase-change cooling for packs.", "domain": "energy"}


def art(c, iid, kind, name="a", content="x = 1", **kw):  # noqa: ANN001, ANN201
    r = c.post(f"{B}/ideas/{iid}/artifacts", json={"kind": kind, "name": name, "content": content, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def adv(c, iid, to, **kw):  # noqa: ANN001, ANN201
    return c.post(f"{B}/ideas/{iid}/advance", json={"to_stage": to, **kw})


def to_prototype(c):  # noqa: ANN001, ANN201
    iid = c.post(f"{B}/ideas", json=IDEA).json()["id"]
    assert adv(c, iid, "feasibility").status_code == 200
    art(c, iid, "note", "feas")
    assert adv(c, iid, "research").status_code == 200
    art(c, iid, "report", "findings")
    assert adv(c, iid, "design").status_code == 200
    art(c, iid, "design", "spec")
    assert adv(c, iid, "prototype").status_code == 200
    return iid


def to_human_review(c, sandbox_stub):  # noqa: ANN001, ANN201
    iid = to_prototype(c)
    code = art(c, iid, "code", "main.py", language="python")
    tests = art(c, iid, "tests", "test_main.py", "def test_a(): pass", language="python")
    assert adv(c, iid, "testing").status_code == 200
    r = c.post(f"{B}/ideas/{iid}/prototype-run", json={"code_artifact_id": code["id"], "tests_artifact_id": tests["id"]})
    assert r.status_code == 201, r.text
    r = adv(c, iid, "evaluation", evaluation={"criteria": {"cost": 0.7}})
    assert r.status_code == 200, r.text
    assert adv(c, iid, "human_review").status_code == 200
    return iid


def decide(sf, tenant, aid, decider):  # noqa: ANN001, ANN201
    with sf() as s:
        security.decide_approval(s, decider, uuid.UUID(aid), "approve", "ok")
        s.commit()


def pending_approval(sf, tenant):  # noqa: ANN001, ANN201
    with sf() as s:
        a = s.execute(select(SecurityApproval).where(SecurityApproval.tenant_id == tenant,
                                                     SecurityApproval.action == "innovation.release")).scalars().first()
        return str(a.id)


def test_module_loaded_and_permissions(client, app, as_user, make_ctx) -> None:  # noqa: ANN001
    assert client.get(f"{B}/ideas").status_code == 401
    as_user(make_ctx(["viewer"], permissions={"innovation:read"}))
    assert client.get(f"{B}/ideas").status_code == 200
    assert client.post(f"{B}/ideas", json=IDEA).status_code == 403
    assert client.post(f"{B}/ideas/{uuid.uuid4()}/review", json={"decision": "reject", "note": "nope"}).status_code == 403
    as_user(make_ctx(["viewer"], permissions={"innovation:write"}))
    assert client.post(f"{B}/ideas/{uuid.uuid4()}/review", json={"decision": "reject", "note": "nope"}).status_code == 403


def test_create_list_filter_and_isolation(authed_client, as_user, make_ctx, tenant_b) -> None:  # noqa: ANN001
    c = authed_client
    r = c.post(f"{B}/ideas", json=IDEA)
    assert r.status_code == 201 and r.json()["stage"] == "idea" and r.json()["last_test_passed"] is None
    iid = r.json()["id"]
    assert c.get(f"{B}/ideas?q=cooling").json()["items"][0]["id"] == iid
    assert c.get(f"{B}/ideas?q=%25").json()["items"] == []
    assert c.get(f"{B}/ideas?stage=design").json()["items"] == []
    assert c.get(f"{B}/ideas?stage=bogus").status_code == 422
    a = art(c, iid, "note")
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{B}/ideas/{iid}").status_code == 404
    assert c.get(f"{B}/ideas").json()["items"] == []
    assert c.get(f"{B}/artifacts/{a['id']}/content").status_code == 404
    assert c.post(f"{B}/ideas/{iid}/advance", json={"to_stage": "feasibility"}).status_code == 404


def test_stage_gates_and_no_skips(authed_client) -> None:  # noqa: ANN001
    c = authed_client
    iid = c.post(f"{B}/ideas", json=IDEA).json()["id"]
    assert adv(c, iid, "design").status_code == 409  # skip
    assert adv(c, iid, "feasibility").status_code == 200
    assert adv(c, iid, "research").status_code == 409  # gate: needs note
    art(c, iid, "note")
    assert adv(c, iid, "research").status_code == 200
    assert adv(c, iid, "feasibility").status_code == 409  # no reverse
    assert adv(c, iid, "design").status_code == 409  # needs report
    for s in ("approved_release", "rejected"):
        assert adv(c, iid, s).status_code == 409
    assert adv(c, iid, "archived").status_code == 200
    assert adv(c, iid, "design").status_code == 409  # terminal


def test_artifact_content_is_raw_and_hash_matches(authed_client) -> None:  # noqa: ANN001
    import hashlib
    c = authed_client
    iid = c.post(f"{B}/ideas", json=IDEA).json()["id"]
    a = art(c, iid, "note", content="<script>alert(1)</script>")
    assert a["sha256"] == hashlib.sha256(b"<script>alert(1)</script>").hexdigest() and a["size"] == 25
    r = c.get(f"{B}/artifacts/{a['id']}/content")
    assert r.text == "<script>alert(1)</script>"
    assert r.headers["content-type"].startswith("text/plain") and r.headers["x-content-type-options"] == "nosniff"
    assert [x["id"] for x in c.get(f"{B}/ideas/{iid}/artifacts").json()] == [a["id"]]
    assert c.get(f"{B}/ideas/{iid}").json()["artifact_count"] == 1


def test_prototype_run_via_sandbox_only(authed_client, sandbox_stub) -> None:  # noqa: ANN001
    c = authed_client
    iid = to_prototype(c)
    code = art(c, iid, "code", "m.py", "print(1)", language="python")
    tests = art(c, iid, "tests", "t.py", "def test_x(): pass")
    note = art(c, iid, "note", "n")
    body = {"code_artifact_id": code["id"], "tests_artifact_id": tests["id"]}
    assert c.post(f"{B}/ideas/{iid}/prototype-run", json={"code_artifact_id": note["id"]}).status_code == 422
    assert c.post(f"{B}/ideas/{iid}/prototype-run", json={"code_artifact_id": code["id"],
                                                          "tests_artifact_id": code["id"]}).status_code == 422
    r = c.post(f"{B}/ideas/{iid}/prototype-run", json=body)
    assert r.status_code == 201 and r.json()["purpose"] == "innovation" and r.json()["status"] == "succeeded"
    assert sandbox_stub.calls[0].purpose == "innovation" and sandbox_stub.calls[0].code == "print(1)"
    assert sandbox_stub.calls[0].tests == "def test_x(): pass"
    idea = c.get(f"{B}/ideas/{iid}").json()
    assert idea["last_test_passed"] is True and idea["sandbox_run_ids"] == [r.json()["id"]]
    # new code invalidates the previous result
    art(c, iid, "code", "m2.py")
    assert c.get(f"{B}/ideas/{iid}").json()["last_test_passed"] is None


def test_prototype_run_wrong_stage_and_other_idea(authed_client, sandbox_stub) -> None:  # noqa: ANN001
    c = authed_client
    iid = c.post(f"{B}/ideas", json=IDEA).json()["id"]
    code = art(c, iid, "code")
    assert c.post(f"{B}/ideas/{iid}/prototype-run", json={"code_artifact_id": code["id"]}).status_code == 409
    other = to_prototype(c)
    assert c.post(f"{B}/ideas/{other}/prototype-run", json={"code_artifact_id": code["id"]}).status_code == 422
    assert sandbox_stub.calls == []


def test_sandbox_unavailable_means_not_executed(authed_client) -> None:  # noqa: ANN001
    c = authed_client
    registry.unregister_service("sandbox")  # the real app registers the sandbox module; simulate it being absent
    iid = to_prototype(c)
    code = art(c, iid, "code")
    r = c.post(f"{B}/ideas/{iid}/prototype-run", json={"code_artifact_id": code["id"]})
    assert r.status_code == 503 and "NOT executed" in r.text


def test_test_outcomes_gate_evaluation(authed_client, sandbox_stub) -> None:  # noqa: ANN001
    c = authed_client
    iid = to_prototype(c)
    code = art(c, iid, "code")
    tests = art(c, iid, "tests")
    adv(c, iid, "testing")
    run = {"code_artifact_id": code["id"], "tests_artifact_id": tests["id"]}
    assert adv(c, iid, "evaluation").status_code == 409  # never ran
    sandbox_stub.status = SandboxRunStatus.failed
    sandbox_stub.tests = RunTestSummary(total=3, passed=2, failed=1)
    c.post(f"{B}/ideas/{iid}/prototype-run", json=run)
    assert c.get(f"{B}/ideas/{iid}").json()["last_test_passed"] is False
    assert adv(c, iid, "evaluation").status_code == 409
    sandbox_stub.status, sandbox_stub.tests = SandboxRunStatus.succeeded, None  # no tests executed: no pass claim
    c.post(f"{B}/ideas/{iid}/prototype-run", json=run)
    assert c.get(f"{B}/ideas/{iid}").json()["last_test_passed"] is None
    sandbox_stub.status = SandboxRunStatus.refused
    sandbox_stub.tests = None
    c.post(f"{B}/ideas/{iid}/prototype-run", json=run)
    assert c.get(f"{B}/ideas/{iid}").json()["last_test_passed"] is None
    assert adv(c, iid, "evaluation").status_code == 409
    sandbox_stub.status, sandbox_stub.tests = SandboxRunStatus.succeeded, RunTestSummary(total=2, passed=2)
    c.post(f"{B}/ideas/{iid}/prototype-run", json=run)
    r = adv(c, iid, "evaluation", evaluation={"criteria": {"novelty": 0.4}})
    assert r.status_code == 200
    ev = r.json()["evaluation"]
    assert ev["supplied"] == {"criteria": {"novelty": 0.4}} and ev["derived"]["tests"]["passed"] == 2


def test_review_separation_of_duties_and_bound_approval(authed_client, sandbox_stub, session_factory, tenant_a,  # noqa: ANN001
                                                        as_user, make_ctx) -> None:
    c = authed_client  # owner = creator
    iid = to_human_review(c, sandbox_stub)
    note = {"decision": "approve", "note": "looks fine"}
    assert c.post(f"{B}/ideas/{iid}/review", json=note).status_code == 403  # creator cannot review own idea
    assert adv(c, iid, "approved_release").status_code == 409
    assert c.get(f"{B}/ideas/{iid}/release-record").status_code == 404
    assert c.post(f"{B}/ideas/{iid}/artifacts", json={"kind": "note", "name": "late", "content": "x"}).status_code == 409
    reviewer = make_ctx(["owner"])
    as_user(reviewer)
    r = c.post(f"{B}/ideas/{iid}/review", json=note)  # creates a pending approval, deploys/records nothing
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    assert c.get(f"{B}/ideas/{iid}").json()["stage"] == "human_review"
    aid = pending_approval(session_factory, tenant_a)
    r = c.post(f"{B}/ideas/{iid}/review", json={**note, "approval_id": aid})
    assert r.status_code == 409  # approval still pending
    with session_factory() as s:  # requester cannot self-approve
        try:
            security.decide_approval(s, reviewer, uuid.UUID(aid), "approve", "me")
            raise AssertionError("self approval allowed")
        except Exception as e:  # noqa: BLE001
            assert "own" in str(e)
    creator_ctx = make_ctx(["owner"])
    decide(session_factory, tenant_a, aid, creator_ctx)
    r = c.post(f"{B}/ideas/{iid}/review", json={**note, "approval_id": aid})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["stage"] == "approved_release" and out["release_record_id"] and out["reviewed_by"] == str(reviewer.user_id)
    rr = c.get(f"{B}/ideas/{iid}/release-record").json()
    assert rr["deploys_nothing"] is True and rr["approved_by"] == str(reviewer.user_id)
    assert set(rr["artifact_hashes"]) >= {"code/main.py", "tests/test_main.py"}
    # approval is single-use
    assert c.post(f"{B}/ideas/{iid}/review", json={**note, "approval_id": aid}).status_code == 409
    with session_factory() as s:
        acts = {a for (a,) in s.execute(select(AuditEvent.action)).all()}
    assert {"innovation.idea.create", "innovation.idea.advance", "innovation.artifact.create",
            "innovation.prototype.run", "innovation.release"} <= acts


def test_approval_bound_to_exact_artifacts(authed_client, sandbox_stub, session_factory, tenant_a, as_user,  # noqa: ANN001
                                           make_ctx) -> None:
    c = authed_client
    iid = to_human_review(c, sandbox_stub)
    reviewer = make_ctx(["owner"])
    as_user(reviewer)
    note = {"decision": "approve", "note": "fine"}
    c.post(f"{B}/ideas/{iid}/review", json=note)
    aid = pending_approval(session_factory, tenant_a)
    decide(session_factory, tenant_a, aid, make_ctx(["owner"]))
    # an approval bound to something else (different idea) is refused
    r = c.post(f"{B}/ideas/{uuid.uuid4()}/review", json={**note, "approval_id": aid})
    assert r.status_code == 404
    other = to_human_review(as_creator(c, as_user, make_ctx), sandbox_stub)
    as_user(reviewer)
    r = c.post(f"{B}/ideas/{other}/review", json={**note, "approval_id": aid})
    assert r.status_code == 403
    assert c.get(f"{B}/ideas/{other}").json()["stage"] == "human_review"


def as_creator(c, as_user, make_ctx):  # noqa: ANN001, ANN201
    as_user(make_ctx(["owner"]))
    return c


def test_reject_and_idea_not_approvable_without_passing_tests(authed_client, sandbox_stub, as_user, make_ctx) -> None:  # noqa: ANN001
    c = authed_client
    iid = to_human_review(c, sandbox_stub)
    as_user(make_ctx(["owner"]))
    r = c.post(f"{B}/ideas/{iid}/review", json={"decision": "reject", "note": "not viable"})
    assert r.status_code == 200 and r.json()["stage"] == "rejected"
    assert c.get(f"{B}/ideas/{iid}/release-record").status_code == 404
    assert c.post(f"{B}/ideas/{iid}/review", json={"decision": "reject", "note": "again"}).status_code == 409


def test_review_wrong_stage(authed_client, as_user, make_ctx) -> None:  # noqa: ANN001
    c = authed_client
    iid = c.post(f"{B}/ideas", json=IDEA).json()["id"]
    as_user(make_ctx(["owner"]))
    assert c.post(f"{B}/ideas/{iid}/review", json={"decision": "reject", "note": "nope"}).status_code == 409


def test_stage_order_matches_contract_and_gates_cover_all() -> None:
    assert svc.GATES.keys() == set(STAGE_ORDER[1:-1])
    assert IdeaStage.approved_release not in svc.GATES
