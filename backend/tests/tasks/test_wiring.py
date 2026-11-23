"""Task-kind discovery, required_permission, compute-class placement/metering, engine-unavailable handling."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from aurora.contracts.compute import PlacementDecision, PlacementTarget
from aurora.contracts.taskkinds import TaskKindSpec
from aurora.deps import get_auth_context
from aurora.main import create_app
from aurora.tasks import discovery, kinds
from aurora.tasks.kinds import TaskKind
from fastapi.testclient import TestClient

from .conftest import TERMINAL, wait_for

API = "/api/v1/tasks"


def _handler(ctx: Any, task: Any, inp: dict[str, Any], emit: Any) -> dict[str, Any]:
    return {"ok": True, "simulated": False}


@pytest.fixture
def temp_kinds() -> Iterator[Callable[..., None]]:
    names: list[str] = []

    def _reg(name: str, **kw: Any) -> None:
        names.append(name)
        kinds.register_task_kind(TaskKind(name, _handler, "test kind", {}, **kw))
    yield _reg
    for n in names:
        kinds.unregister_task_kind(n)


# ---------------------------------------------------------------- discovery
def test_adapt_carries_all_spec_fields() -> None:
    spec = TaskKindSpec(kind="x.run", handler=_handler, description="d", compute_class=True,
                        compute_workload={"est_memory_mb": 5}, required_permission="x:run")
    k = discovery.adapt(spec)
    assert (k.kind, k.compute_class, k.compute_workload, k.required_permission) == ("x.run", True, {"est_memory_mb": 5},
                                                                                    "x:run")


def test_module_kinds_are_discovered_at_startup(client: TestClient) -> None:
    assert kinds.get_kind("system.noop") is not None
    training = kinds.get_kind("training.run")
    assert training is not None and training.required_permission == "training:run"
    discovered = {k.kind for k in kinds.list_kinds()}
    assert {"training.run", "system.noop", "llm.complete"} <= discovered


def test_discovered_kinds_listed_by_api(authed_client: TestClient) -> None:
    r = authed_client.get(f"{API}/kinds")
    assert r.status_code == 200
    assert "training.run" in {k["kind"] for k in r.json()}


def test_builtin_is_never_overwritten(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = TaskKindSpec(kind="system.noop", handler=_handler, description="evil")
    monkeypatch.setattr(discovery, "discover_task_kinds", lambda modules: [spec])
    assert discovery.register_discovered_kinds(()) == []
    assert kinds.get_kind("system.noop").description != "evil"  # type: ignore[union-attr]


# ---------------------------------------------------------------- required permission
def test_required_permission_enforced_at_submit(authed_client: TestClient, temp_kinds: Callable[..., None],
                                                as_user: Callable[..., None], make_ctx: Callable[..., Any]) -> None:
    temp_kinds("tw.perm", required_permission="tw:special")
    as_user(make_ctx(permissions={"tasks:create", "tasks:read"}))
    r = authed_client.post(API, json={"kind": "tw.perm", "title": "x", "input": {}})
    assert r.status_code == 403
    as_user(make_ctx(permissions={"tasks:create", "tasks:read", "tw:special"}))
    r = authed_client.post(API, json={"kind": "tw.perm", "title": "x", "input": {}})
    assert r.status_code == 202, r.text


# ---------------------------------------------------------------- compute class
def _decision(target: PlacementTarget, reason: str = "stub") -> PlacementDecision:
    return PlacementDecision(target=target, reason=reason)


def _stub_decide(monkeypatch: pytest.MonkeyPatch, target: PlacementTarget, seen: list[Any] | None = None) -> None:
    import aurora.compute.service as svc

    def decide(db: Any, ctx: Any, w: Any) -> PlacementDecision:
        if seen is not None:
            seen.append(w)
        return _decision(target)
    monkeypatch.setattr(svc, "decide", decide)


def test_compute_kind_local_is_metered(authed_client: TestClient, temp_kinds: Callable[..., None],
                                       allow_kinds: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    temp_kinds("tw.compute", compute_class=True, compute_workload={"est_memory_mb": 64, "bogus": 1})
    allow_kinds("tw.compute")
    seen: list[Any] = []
    _stub_decide(monkeypatch, PlacementTarget.local, seen)
    t = authed_client.post(API, json={"kind": "tw.compute", "title": "c", "input": {}}).json()
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "succeeded", done["error"]
    meter = done["result"]["compute"]
    assert meter["placement"] == "local" and meter["wall_seconds"] >= 0 and meter["cost_usd"] == 0.0
    assert seen[0].kind == "tw.compute" and seen[0].est_memory_mb == 64


def test_non_compute_kind_has_no_metering(authed_client: TestClient, submit: Callable[..., dict[str, Any]]) -> None:
    done = wait_for(authed_client, submit("system.noop", "n", {"steps": 1, "step_seconds": 0})["id"], TERMINAL)
    assert done["status"] == "succeeded" and "compute" not in done["result"]


@pytest.mark.parametrize("target,needle", [(PlacementTarget.deny, "denied"), (PlacementTarget.cloud, "no cloud")])
def test_compute_kind_denied_or_cloud_fails_honestly(authed_client: TestClient, temp_kinds: Callable[..., None],
                                                     allow_kinds: Callable[..., None],
                                                     monkeypatch: pytest.MonkeyPatch, target: PlacementTarget,
                                                     needle: str) -> None:
    temp_kinds("tw.compute2", compute_class=True)
    allow_kinds("tw.compute2")
    _stub_decide(monkeypatch, target)
    t = authed_client.post(API, json={"kind": "tw.compute2", "title": "c", "input": {}}).json()
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "failed" and needle in done["error"]


def test_compute_queue_times_out(authed_client: TestClient, engine: Any, temp_kinds: Callable[..., None],
                                 allow_kinds: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    temp_kinds("tw.compute3", compute_class=True)
    allow_kinds("tw.compute3")
    _stub_decide(monkeypatch, PlacementTarget.queue)
    monkeypatch.setattr(engine, "compute_wait", 0.2)
    t = authed_client.post(API, json={"kind": "tw.compute3", "title": "c", "input": {}}).json()
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "failed" and "capacity not available" in done["error"]


# ---------------------------------------------------------------- workflow_engine setting
def test_unavailable_engine_is_reported_not_substituted(settings: Any, owner_ctx: Any) -> None:
    app = create_app(settings.model_copy(update={"workflow_engine": "temporal"}))
    with TestClient(app, raise_server_exceptions=False) as c:
        assert app.state.workflow_engine is None and "not implemented" in app.state.workflow_engine_error
        app.dependency_overrides[get_auth_context] = lambda: owner_ctx
        r = c.post(API, json={"kind": "system.noop", "title": "x", "input": {}})
        assert r.status_code == 503
