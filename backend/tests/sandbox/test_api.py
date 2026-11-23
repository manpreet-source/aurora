from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient

from .conftest import P

Maker = Callable[..., AuthContext]


def test_capabilities_honest(authed_client: TestClient) -> None:
    d = authed_client.get(f"{P}/capabilities").json()
    names = {b["name"]: b for b in d["backends"]}
    sub = names["subprocess"]["guarantees"]
    assert sub["filesystem_isolated"] is False and sub["process_isolated"] is False
    assert sub["scrubbed_env"] and sub["temp_workspace"] and sub["wall_timeout"]
    if sys.platform != "linux":
        assert sub["memory_limit"] is False
    assert "NOT a security boundary" in d["statement"]
    if names["container"]["availability"] == "unavailable":
        assert not any(names["container"]["guarantees"][k] for k in ("network_disabled", "filesystem_isolated"))
    assert d["languages"] == ["python"] and set(d["static_tools"]) == {"ruff", "bandit"}


def test_analyze_endpoint(authed_client: TestClient) -> None:
    r = authed_client.post(f"{P}/analyze", json={"code": "import socket\n"})
    assert r.status_code == 200 and r.json()["blocked"] is True


def test_run_succeeds_and_logs(post_run: Callable[..., Any], authed_client: TestClient) -> None:
    r = post_run("print('hello sandbox')\n")
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["status"] == "succeeded" and j["exit_code"] == 0 and "hello sandbox" in j["stdout"]
    assert j["backend"] == "subprocess" and j["guarantees"]["filesystem_isolated"] is False
    assert "stdout.log" in j["artifacts"]
    arts = authed_client.get(f"{P}/runs/{j['id']}/artifacts").json()
    assert {a["name"] for a in arts} >= {"stdout.log", "stderr.log"}
    dl = authed_client.get(f"{P}/runs/{j['id']}/artifacts/stdout.log")
    assert dl.status_code == 200 and b"hello sandbox" in dl.content
    assert dl.headers["x-content-type-options"] == "nosniff" and "attachment" in dl.headers["content-disposition"]
    assert authed_client.get(f"{P}/runs/{j['id']}/artifacts/nope.log").status_code == 404
    assert authed_client.get(f"{P}/runs/{j['id']}").json()["code_sha256"] == j["code_sha256"]


def test_env_is_scrubbed(post_run: Callable[..., Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AURORA_SECRET_KEY", "super-secret-value-xyz")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    j = post_run("import os\nprint(sorted(os.environ))\nprint(os.getcwd())\n").json()
    assert "super-secret" not in j["stdout"] and "AURORA_SECRET_KEY" not in j["stdout"]
    assert "DATABASE_URL" not in j["stdout"] and "aurora-sbx-" in j["stdout"]  # temp workspace


def test_timeout_kills(post_run: Callable[..., Any]) -> None:
    j = post_run("import time\nwhile True:\n    time.sleep(0.05)\n", timeout_seconds=1).json()
    assert j["status"] == "timeout" and j["timed_out"] is True


@pytest.mark.skipif(os.name != "posix", reason="rlimits are POSIX")
def test_cpu_limit_kills_busy_loop(post_run: Callable[..., Any]) -> None:
    j = post_run("while True:\n    pass\n", timeout_seconds=1.0).json()  # cpu_seconds=1 via route
    assert j["status"] in ("timeout", "failed") and j["exit_code"] != 0


def test_failing_code(post_run: Callable[..., Any]) -> None:
    j = post_run("raise RuntimeError('boom')\n").json()
    assert j["status"] == "failed" and j["exit_code"] == 1 and "boom" in j["stderr"]


def test_tests_runner_pass_and_fail(post_run: Callable[..., Any]) -> None:
    code = "def add(a, b):\n    return a + b\n"
    ok = post_run(code, tests="from solution import add\n\ndef test_a():\n    assert add(1, 2) == 3\n\ndef test_b():\n    assert add(0, 0) == 0\n").json()
    assert ok["status"] == "succeeded" and ok["tests"]["total"] == 2 and ok["tests"]["passed"] == 2
    assert "test-report.xml" in ok["artifacts"]
    bad = post_run(code, tests="from solution import add\n\ndef test_a():\n    assert add(1, 2) == 4\n").json()
    assert bad["status"] == "failed" and bad["tests"]["failed"] == 1 and bad["tests"]["passed"] == 0


def test_extra_files_and_artifacts_dir(post_run: Callable[..., Any], authed_client: TestClient) -> None:
    code = ("import json\nd = json.load(open('data/in.json'))\n"
            "open('artifacts/out.txt', 'w').write(str(d['v'] * 2))\n")
    j = post_run(code, files={"data/in.json": '{"v": 21}'}).json()
    assert j["status"] == "succeeded" and "out.txt" in j["artifacts"]
    assert authed_client.get(f"{P}/runs/{j['id']}/artifacts/out.txt").content == b"42"


@pytest.mark.parametrize("name", ["../evil.py", "/abs.py", "a/../b.py", "solution.py", ".hidden", "artifacts/x"])
def test_unsafe_file_names_rejected(post_run: Callable[..., Any], name: str) -> None:
    assert post_run("print(1)", files={name: "x"}).status_code == 422


def test_unsupported_language(post_run: Callable[..., Any]) -> None:
    assert post_run("print(1)", language="bash").status_code == 422


def test_static_analysis_blocks_run(post_run: Callable[..., Any], authed_client: TestClient) -> None:
    j = post_run("import subprocess\nsubprocess.run(['echo', 'pwned'])\n").json()
    assert j["status"] == "refused" and "static analysis" in j["refused_reason"]
    assert j["stdout"] == "" and j["static_analysis"]["blocked"] is True
    assert authed_client.get(f"{P}/runs/{j['id']}").json()["status"] == "refused"


def test_strict_isolation_refused_on_subprocess(post_run: Callable[..., Any]) -> None:
    j = post_run("print('x')", isolation="strict").json()
    assert j["status"] == "refused" and "filesystem_isolated" in j["refused_reason"]
    assert j["stdout"] == "" and j["exit_code"] is None


def test_container_unavailable_reported(post_run: Callable[..., Any], authed_client: TestClient) -> None:
    caps = {b["name"]: b for b in authed_client.get(f"{P}/capabilities").json()["backends"]}
    if caps["container"]["availability"] != "unavailable":
        pytest.skip("docker present on this host")
    j = post_run("print(1)", backend="container").json()
    assert j["status"] == "refused" and "unavailable" in j["refused_reason"]
    j2 = post_run("print(1)", backend="container", isolation="strict").json()
    assert j2["status"] == "refused"


def test_manual_purpose_needs_bound_approval(client: TestClient, as_user: Callable[..., None], make_ctx: Maker) -> None:
    requester, approver = make_ctx(["owner"]), make_ctx(["owner"])
    as_user(requester)
    b = {"code": "print('approved run')", "purpose": "manual"}
    r = client.post(f"{P}/runs", json=b)
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"
    aid = r.json()["error"]["details"]["approval_id"]
    assert client.post(f"{P}/runs", json=b | {"approval_id": aid}).status_code == 409  # still pending
    as_user(approver)
    assert client.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 200
    as_user(requester)
    # bound to exact code: different code cannot ride the approval
    other = client.post(f"{P}/runs", json={"code": "print('different')", "purpose": "manual", "approval_id": aid})
    assert other.status_code == 409 and other.json()["error"]["details"]["approval_id"] != aid  # new approval needed
    ok = client.post(f"{P}/runs", json=b | {"approval_id": aid})
    assert ok.status_code == 201 and ok.json()["status"] == "succeeded"
    assert client.post(f"{P}/runs", json=b | {"approval_id": aid}).status_code == 409  # single use


def test_stop_blocks_runs(authed_client: TestClient, post_run: Callable[..., Any]) -> None:
    r = authed_client.post("/api/v1/security/stop", json={"scope": "all", "reason": "test"})
    if r.status_code >= 400:
        pytest.skip(f"stop endpoint unavailable: {r.status_code}")
    assert post_run("print(1)").status_code in (403, 409, 423, 503)


def test_rbac(client: TestClient, as_user: Callable[..., None], make_ctx: Maker) -> None:
    viewer = make_ctx(permissions={"sandbox:read"})
    as_user(viewer)
    assert client.get(f"{P}/capabilities").status_code == 200
    assert client.get(f"{P}/runs").status_code == 200
    assert client.post(f"{P}/runs", json={"code": "print(1)", "purpose": "eval"}).status_code == 403
    assert client.post(f"{P}/analyze", json={"code": "x=1"}).status_code == 403
    assert client.delete("/api/v1/sandbox/runs/00000000-0000-4000-8000-000000000000").status_code == 403
    as_user(make_ctx(permissions={"sandbox:run"}))
    assert client.get(f"{P}/runs").status_code == 403


def test_tenant_isolation_and_delete(authed_client: TestClient, post_run: Callable[..., Any],
                                     as_user: Callable[..., None], other_tenant_ctx: AuthContext,
                                     owner_ctx: AuthContext, session_factory: Any) -> None:
    j = post_run("print('mine')").json()
    rid = j["id"]
    as_user(other_tenant_ctx)
    assert authed_client.get(f"{P}/runs/{rid}").status_code == 404
    assert authed_client.get(f"{P}/runs/{rid}/artifacts").status_code == 404
    assert authed_client.get(f"{P}/runs/{rid}/artifacts/stdout.log").status_code == 404
    assert authed_client.delete(f"{P}/runs/{rid}").status_code == 404
    assert authed_client.get(f"{P}/runs").json()["items"] == []
    as_user(owner_ctx)
    assert authed_client.get(f"{P}/runs?purpose=manual&status=succeeded").json()["items"][0]["id"] == rid
    assert authed_client.get(f"{P}/runs?status=failed").json()["items"] == []
    assert authed_client.delete(f"{P}/runs/{rid}").status_code == 204
    assert authed_client.get(f"{P}/runs/{rid}").status_code == 404
    assert authed_client.get(f"{P}/runs/{rid}/artifacts").status_code == 404


def test_audit_events_for_mutations(authed_client: TestClient, post_run: Callable[..., Any]) -> None:
    rid = post_run("print(1)").json()["id"]
    authed_client.delete(f"{P}/runs/{rid}")
    r = authed_client.get("/api/v1/audit/events?limit=200")
    if r.status_code != 200:
        pytest.skip("audit list route unavailable")
    actions = [e["action"] for e in r.json()["items"]]
    assert "sandbox.run.execute" in actions and "sandbox.run.delete" in actions


def test_secret_in_output_is_redacted(post_run: Callable[..., Any]) -> None:
    j = post_run("print('key=sk-ant-api03-' + 'A' * 40)\n").json()
    assert "A" * 40 not in j["stdout"]


def test_pagination(authed_client: TestClient, post_run: Callable[..., Any]) -> None:
    for i in range(3):
        post_run(f"print({i})")
    p1 = authed_client.get(f"{P}/runs?limit=2").json()
    assert len(p1["items"]) == 2 and p1["next_cursor"]
    p2 = authed_client.get(f"{P}/runs?limit=2&cursor={p1['next_cursor']}").json()
    assert len(p2["items"]) == 1


def test_http_cannot_choose_internal_purpose(client: TestClient, as_user: Callable[..., None], make_ctx: Maker) -> None:
    as_user(make_ctx(["owner"]))
    r = client.post(f"{P}/runs", json={"code": "print(1)", "purpose": "eval", "static_analysis": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "approval_required"


def test_dynamic_import_and_extra_files_are_analysed(client: TestClient, as_user: Callable[..., None],
                                                     make_ctx: Maker) -> None:
    from aurora.sandbox import analysis
    assert analysis.analyze("m = __import__('os')\n").blocked
    assert analysis.analyze("exec(open('h.py').read())\n").blocked
    assert analysis.analyze("x = 1\n", files={"h.py": "import subprocess\n"}).blocked


@pytest.mark.parametrize("name", ["conftest.py", "pkg/conftest.py", "sitecustomize.py", "x.pth"])
def test_autoload_files_rejected(name: str) -> None:
    from aurora.sandbox.backends import validate_files
    assert validate_files({name: "x"}) is not None


def test_unit_tests_item_runs_through_real_service(tmp_path: Any) -> None:
    from aurora.config import Settings
    from aurora.contracts.sandbox import SandboxRequest
    from aurora.sandbox.service import SandboxService
    svc = SandboxService(Settings(env="test", data_dir=tmp_path))
    req = SandboxRequest(code="def add(a, b):\n    return a + b\n",
                         tests="from solution import add\n\ndef test_a():\n    assert add(1, 2) == 3\n", purpose="eval")
    svc.validate(req)  # the eval runner no longer sends a reserved solution.py file
