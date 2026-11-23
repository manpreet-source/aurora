"""training tests: real SQLite, real tasks engine, real numpy trainer on bundled data. No network, no LLM, no GPU."""

from __future__ import annotations

import ast
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from aurora.contracts.intelligence import ExecutionContext
from aurora.db import session_scope
from aurora.training import service as svc
from aurora.training.runner import execute_job
from aurora.training.trainers import NumpySoftmaxTrainer
from fastapi.testclient import TestClient

B = "/api/v1/training"


def ds_body(**kw: Any) -> dict[str, Any]:
    return {"name": "demo", "items": svc.bundled_demo_items(), "source": "authored for Aurora tests",
            "license": "CC0-1.0", **kw}


def make_dataset(c: TestClient, split: bool = True, **kw: Any) -> dict[str, Any]:
    r = c.post(f"{B}/datasets", json=ds_body(**kw))
    assert r.status_code == 201, r.text
    d = r.json()
    if split:
        s = c.post(f"{B}/datasets/{d['id']}/split", json={"seed": 1})
        assert s.status_code == 200, s.text
        d = s.json()
    return d


def wait_job(c: TestClient, job_id: str, timeout: float = 30.0) -> dict[str, Any]:
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"{B}/jobs/{job_id}").json()
        if j["state"] in ("succeeded", "failed", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"job did not finish: {j}")


def train(c: TestClient, ds_id: str, name: str = "intent", **cfg: Any) -> dict[str, Any]:
    r = c.post(f"{B}/jobs", json={"name": name, "dataset_id": ds_id, "config": {"epochs": 40, **cfg}})
    assert r.status_code == 202, r.text
    return wait_job(c, r.json()["id"])


# ---------------------------------------------------------------- basics
def test_module_loaded_and_trainers_honest(authed_client: TestClient, app: Any) -> None:
    assert any("training" in str(m) and "loaded" in str(m) for m in app.state.module_status)
    t = {x["name"]: x for x in authed_client.get(f"{B}/trainers").json()}
    assert t["numpy_softmax"]["availability"] == "available" and t["numpy_softmax"]["requires_gpu"] is False
    g = t["gpu_transformer_finetune"]
    assert g["availability"] == "unavailable" and g["requires_gpu"] is True and "no CUDA" in g["detail"]


def test_dataset_validation_provenance_dedup(authed_client: TestClient) -> None:
    items = svc.bundled_demo_items() + [{"id": "dup", "text": "WHAT is the weather forecast for tomorrow in Berlin!",
                                         "label": "weather"}]
    d = authed_client.post(f"{B}/datasets", json=ds_body(items=items)).json()
    assert d["status"] == "valid" and d["item_count"] == 40 and d["duplicates_removed"] == 1
    assert d["label_counts"] == {"finance": 10, "sports": 10, "tech": 10, "weather": 10}
    assert d["source"] and d["license"] and len(d["sha256"]) == 64
    again = authed_client.post(f"{B}/datasets", json=ds_body(items=items)).json()
    assert again["sha256"] == d["sha256"]  # deterministic content hash
    assert authed_client.get(f"{B}/datasets/{d['id']}").json()["id"] == d["id"]
    assert len(authed_client.get(f"{B}/datasets?limit=1").json()["items"]) == 1


def test_dataset_invalid_cases(authed_client: TestClient) -> None:
    items = [{"id": "a", "text": "same text", "label": "x"}, {"id": "b", "text": "Same text.", "label": "y"},
             {"id": "c", "text": "", "label": "x"}, {"id": "d", "text": "ok", "label": 5}]
    d = authed_client.post(f"{B}/datasets", json=ds_body(items=items)).json()
    assert d["status"] == "invalid" and any("conflicting" in e for e in d["errors"]) and len(d["errors"]) >= 3
    lic = authed_client.post(f"{B}/datasets", json=ds_body(license="unknown")).json()
    assert lic["status"] == "invalid"
    for bad in ("all rights reserved", "tbd", "n.a.", "proprietary - no derivatives", "-", "?"):
        r = authed_client.post(f"{B}/datasets", json=ds_body(name=f"l-{abs(hash(bad))}", license=bad)).json()
        assert r["status"] == "invalid" and any("allowlist" in e for e in r["errors"]), bad
    assert authed_client.post(f"{B}/datasets", json={**ds_body(), "source": ""}).status_code == 422
    assert authed_client.post(f"{B}/datasets/{d['id']}/split", json={}).status_code == 422


def test_split_is_leakage_checked_and_keeps_near_duplicates_together(authed_client: TestClient) -> None:
    base = svc.bundled_demo_items()
    near = [{"id": f"n{i}", "text": it["text"] + " please", "label": it["label"]} for i, it in enumerate(base[:10])]
    d = make_dataset(authed_client, items=base + near)
    assert d["splits"] and sum(d["splits"].values()) == 50 and all(v > 0 for v in d["splits"].values())
    assert d["leakage"]["ok"] is True
    assert authed_client.post(f"{B}/datasets/{d['id']}/split", json={"ratios": [0.5, 0.5, 0.5]}).status_code == 422


# ---------------------------------------------------------------- trainer (pure)
def test_numpy_trainer_learns_and_is_deterministic() -> None:
    items = svc.bundled_demo_items()
    tr = [x for i, x in enumerate(items) if i % 10 < 6]
    va = [x for i, x in enumerate(items) if i % 10 in (6, 7)]
    te = [x for i, x in enumerate(items) if i % 10 > 7]
    cfg = {"epochs": 60, "seed": 3}
    r1 = NumpySoftmaxTrainer().train(tr, va, te, cfg)
    r2 = NumpySoftmaxTrainer().train(tr, va, te, cfg)
    assert r1.model_bytes == r2.model_bytes and r1.simulated is False
    assert r1.metrics["train"]["accuracy"] > 0.9 and r1.metrics["test"]["accuracy"] > 0.5  # chance is 0.25
    assert NumpySoftmaxTrainer().evaluate(r1.model_bytes, te)["accuracy"] == r1.metrics["test"]["accuracy"]
    assert NumpySoftmaxTrainer().predict(r1.model_bytes, ["will it rain and how windy"]) == ["weather"]


def test_trainer_config_validation() -> None:
    from aurora.errors import ValidationFailed
    tr = NumpySoftmaxTrainer()
    for bad in ({"nope": 1}, {"epochs": 0}, {"lr": -1}, {"epochs": 1.5}, {"epochs": True}):
        with pytest.raises(ValidationFailed):
            tr.validate_config(bad)


# ---------------------------------------------------------------- jobs end to end (real engine)
def test_job_end_to_end_checkpoints_model_registry(authed_client: TestClient, app: Any) -> None:
    c = authed_client
    d = make_dataset(c)
    j = train(c, d["id"], checkpoint_every=10)
    assert j["state"] == "succeeded", j
    assert j["metrics"]["test"]["accuracy"] > 0.25 and  j["metrics"]["demonstration_scale"] is True
    assert j["simulated"] is False and j["model_id"] and j["task_id"]
    cps = c.get(f"{B}/jobs/{j['id']}/checkpoints").json()
    assert [x["epoch"] for x in cps] == [10, 20, 30, 40] and all(len(x["sha256"]) == 64 for x in cps)
    m = c.get(f"{B}/models/{j['model_id']}").json()
    assert m["version"] == 1 and m["stage"] == "candidate" and m["job_id"] == j["id"]
    assert c.get(f"{B}/models?name=intent&stage=candidate").json()["items"][0]["id"] == m["id"]
    # the same name trains version 2
    j2 = train(c, d["id"], epochs=40)
    assert c.get(f"{B}/models/{j2['model_id']}").json()["version"] == 2
    assert c.get(f"{B}/jobs?state=succeeded").json()["items"]
    from aurora.training.models import TrainingModelVersion
    with session_scope(app.state.session_factory) as s:
        row = s.get(TrainingModelVersion, uuid.UUID(m["id"]))
        assert row is not None and (row.blob or row.object_id)  # inline blob, or the object store when that module is loaded


def test_job_requires_split_and_valid_dataset_and_available_trainer(authed_client: TestClient) -> None:
    c = authed_client
    d = make_dataset(c, split=False)
    r = c.post(f"{B}/jobs", json={"name": "x", "dataset_id": d["id"]})
    assert r.status_code == 422 and "Split" in r.text
    d = make_dataset(c)
    g = c.post(f"{B}/jobs", json={"name": "x", "dataset_id": d["id"], "trainer": "gpu_transformer_finetune"})
    assert g.status_code == 503 and g.json()["error"]["code"] == "unavailable"
    assert c.post(f"{B}/jobs", json={"name": "x", "dataset_id": d["id"], "trainer": "nope"}).status_code == 422
    assert c.post(f"{B}/jobs", json={"name": "x", "dataset_id": d["id"], "config": {"bogus": 1}}).status_code == 422
    assert c.post(f"{B}/jobs", json={"name": "x", "dataset_id": str(uuid.uuid4())}).status_code == 404


def test_leakage_blocks_training(authed_client: TestClient, app: Any) -> None:
    from aurora.training.models import TrainingDataset
    c = authed_client
    d = make_dataset(c)
    with session_scope(app.state.session_factory) as s:  # simulate a tampered split: same text in train and test
        row = s.get(TrainingDataset, uuid.UUID(d["id"]))
        assert row is not None
        a, b = row.splits["train"][0], row.splits["test"][0]
        row.items = [{**i, "text": next(x["text"] for x in row.items if x["id"] == a)} if i["id"] == b else i
                     for i in row.items]
    r = c.post(f"{B}/jobs", json={"name": "x", "dataset_id": d["id"]})
    assert r.status_code == 422 and "leak" in r.text


class _Emit:
    task_id = None

    def __init__(self, factory: Any, auth: AuthContext) -> None:
        self.f, self.auth = factory, auth

    @contextmanager
    def session(self) -> Any:
        with session_scope(self.f, tenant_id=self.auth.tenant_id) as s:
            yield s

    def progress(self, *a: Any, **k: Any) -> None: ...


def test_cancel_before_run_and_cancel_token(authed_client: TestClient, app: Any, owner_ctx: AuthContext) -> None:
    from aurora.contracts.intelligence import Cancelled
    c = authed_client
    d = make_dataset(c)
    ex = ExecutionContext(owner_ctx)
    ex.cancel.cancel("test")
    # make a queued job row directly (no engine) and run the handler with a pre-cancelled token
    with session_scope(app.state.session_factory, tenant_id=owner_ctx.tenant_id) as s:
        from aurora.training.models import TrainingJob
        j = TrainingJob(tenant_id=owner_ctx.tenant_id, name="cx", dataset_id=uuid.UUID(d["id"]), trainer="numpy_softmax",
                        config=NumpySoftmaxTrainer().validate_config({}), state="queued", created_by=owner_ctx.user_id)
        s.add(j)
        s.flush()
        jid = j.id
    with pytest.raises(Cancelled):
        execute_job(ex, _Emit(app.state.session_factory, owner_ctx), jid)
    assert c.get(f"{B}/jobs/{jid}").json()["state"] == "cancelled"
    assert c.post(f"{B}/jobs/{jid}/cancel").status_code == 409  # terminal


def test_cancel_api_marks_job(authed_client: TestClient, app: Any, owner_ctx: AuthContext) -> None:
    from aurora.training.models import TrainingJob
    c = authed_client
    d = make_dataset(c)
    with session_scope(app.state.session_factory, tenant_id=owner_ctx.tenant_id) as s:
        j = TrainingJob(tenant_id=owner_ctx.tenant_id, name="cx", dataset_id=uuid.UUID(d["id"]), trainer="numpy_softmax",
                        config={}, state="queued", created_by=owner_ctx.user_id)
        s.add(j)
        s.flush()
        jid = j.id
    r = c.post(f"{B}/jobs/{jid}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled" and r.json()["finished_at"]


# ---------------------------------------------------------------- registry: stages, approvals, regression, rollback
def two_versions(c: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    d = make_dataset(c)
    j1, j2 = train(c, d["id"], seed=0), train(c, d["id"], seed=1)
    assert j1["state"] == j2["state"] == "succeeded"
    return c.get(f"{B}/models/{j1['model_id']}").json(), c.get(f"{B}/models/{j2['model_id']}").json()


def approve_as_other(c: TestClient, as_user: Callable[..., None], make_ctx: Callable[..., AuthContext],
                     owner: AuthContext, approval_id: str) -> None:
    as_user(make_ctx(["owner"], tenant_id=owner.tenant_id))
    r = c.post(f"/api/v1/security/approvals/{approval_id}/decide", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    as_user(owner)


def test_regression_compare_stage_flow_and_approval(authed_client: TestClient, as_user: Callable[..., None],
                                                     make_ctx: Callable[..., AuthContext],
                                                     owner_ctx: AuthContext) -> None:
    c = authed_client
    v1, v2 = two_versions(c)
    r1 = c.post(f"{B}/models/{v1['id']}/regression-test").json()
    assert r1["passed"] is None and "no earlier version" in r1["detail"]["reason"]
    # cannot skip stages, cannot validate before a regression test
    assert c.post(f"{B}/models/{v2['id']}/stage", json={"stage": "validated"}).status_code == 409
    assert c.post(f"{B}/models/{v2['id']}/stage", json={"stage": "active"}).status_code == 409
    reg = c.post(f"{B}/models/{v2['id']}/regression-test").json()
    assert reg["passed"] is True and reg["detail"]["previous_version"] == 1 and reg["detail"]["n_items"] >= 2
    cmp_ = c.post(f"{B}/models/{v2['id']}/compare", json={"other_id": v1["id"]}).json()
    assert cmp_["comparable"] is True and "test.accuracy" in cmp_["deltas"] and cmp_["a"] == v2["id"]
    for m in (v1, v2):
        assert c.post(f"{B}/models/{m['id']}/stage", json={"stage": "validated"}).status_code == 200
    # active needs an approval: first call raises approval_required with an id
    r = c.post(f"{B}/models/{v1['id']}/stage", json={"stage": "active"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    aid = r.json()["error"]["details"]["approval_id"]
    # self-approval is refused
    assert c.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 403
    approve_as_other(c, as_user, make_ctx, owner_ctx, aid)
    # an approval bound to v1 cannot promote v2
    assert c.post(f"{B}/models/{v2['id']}/stage", json={"stage": "active", "approval_id": aid}).status_code == 403
    ok = c.post(f"{B}/models/{v1['id']}/stage", json={"stage": "active", "approval_id": aid})
    assert ok.status_code == 200 and ok.json()["stage"] == "active"
    # single use
    assert c.post(f"{B}/models/{v1['id']}/stage", json={"stage": "retired", "approval_id": aid}).status_code in (200, 409)
    # promote v2 -> v1 retired; then roll back to v1 (also needs approval)
    r = c.post(f"{B}/models/{v2['id']}/stage", json={"stage": "active"})
    assert r.status_code == 409
    approve_as_other(c, as_user, make_ctx, owner_ctx, r.json()["error"]["details"]["approval_id"])
    assert c.post(f"{B}/models/{v2['id']}/stage", json={"stage": "active"}).json()["stage"] == "active"
    assert c.get(f"{B}/models/{v1['id']}").json()["stage"] == "retired"
    rb = c.post(f"{B}/models/{v1['id']}/rollback", json={"stage": "active"})
    assert rb.status_code == 409 and rb.json()["error"]["code"] == "approval_required"
    approve_as_other(c, as_user, make_ctx, owner_ctx, rb.json()["error"]["details"]["approval_id"])
    out = c.post(f"{B}/models/{v1['id']}/rollback", json={"stage": "active"})
    assert out.status_code == 200, out.text
    assert out.json() == {"name": "intent", "restored_version": 1, "previous_active_version": 2}
    assert c.get(f"{B}/models/{v2['id']}").json()["stage"] == "retired"
    assert c.get(f"{B}/models/{v1['id']}").json()["stage"] == "active"
    assert c.post(f"{B}/models/{v1['id']}/rollback", json={"stage": "validated"}).status_code == 422
    ev = c.get("/api/v1/audit/events?limit=200").json()["items"]
    actions = {e["action"] for e in ev}
    assert {"training.dataset.create", "training.job.create", "training.model.stage", "training.model.rollback",
            "training.model.regression_test", "training.dataset.split"} <= actions


# ---------------------------------------------------------------- RBAC + tenant isolation
def test_rbac_and_tenant_isolation(authed_client: TestClient, as_user: Callable[..., None],
                                   make_ctx: Callable[..., AuthContext], tenant_b: uuid.UUID,
                                   owner_ctx: AuthContext) -> None:
    c = authed_client
    d = make_dataset(c)
    j = train(c, d["id"])
    viewer = make_ctx(["viewer"], tenant_id=owner_ctx.tenant_id, permissions={"training:read"})
    as_user(viewer)
    assert c.get(f"{B}/datasets").status_code == 200
    assert c.post(f"{B}/datasets", json=ds_body()).status_code == 403
    assert c.post(f"{B}/models/{j['model_id']}/regression-test").status_code == 403
    assert c.post(f"{B}/models/{j['model_id']}/stage", json={"stage": "retired"}).status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{B}/datasets/{d['id']}").status_code == 404
    assert c.get(f"{B}/jobs/{j['id']}").status_code == 404
    assert c.get(f"{B}/models/{j['model_id']}").status_code == 404
    assert c.get(f"{B}/jobs/{j['id']}/checkpoints").status_code == 404
    assert c.post(f"{B}/models/{j['model_id']}/compare", json={"other_id": j["model_id"]}).status_code == 404
    assert c.get(f"{B}/datasets").json()["items"] == []
    as_user(None)
    assert c.get(f"{B}/datasets").status_code == 401


def test_training_never_touches_gateway_models() -> None:
    root = Path(svc.__file__).parent
    for f in root.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not any(x in node.module for x in ("gateway", "sandbox")), (f.name, node.module)


def test_split_is_frozen_once_a_job_references_the_dataset(authed_client: TestClient) -> None:
    c = authed_client
    d = make_dataset(c)
    assert train(c, d["id"])["state"] == "succeeded"
    r = c.post(f"{B}/datasets/{d['id']}/split", json={"seed": 99})
    assert r.status_code == 409, r.text
    assert c.get(f"{B}/datasets/{d['id']}").json()["splits"] == d["splits"]  # unchanged
