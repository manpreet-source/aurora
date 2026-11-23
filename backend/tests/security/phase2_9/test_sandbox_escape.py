"""Sandbox: escape attempts (env secrets, host file read, network, symlink/artifact tricks) and approval binding.

The subprocess backend documents itself as NOT a security boundary. These tests therefore pin two things:
(1) every guarantee the module DOES claim actually holds when probed by hostile code, and
(2) every guarantee it does NOT hold is reported as False (the report must never over-claim).
Probe code only reads canary files / env canaries created by the test and connects to a loopback listener it owns.
"""

from __future__ import annotations

import json
import socket
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from aurora.config import Settings
from aurora.contracts.common import AuthContext
from aurora.contracts.sandbox import IsolationLevel, SandboxBackendName, SandboxRequest
from aurora.errors import AppError
from aurora.sandbox.backends import validate_files
from aurora.sandbox.service import SandboxService
from sqlalchemy.orm import Session

from .conftest import P, err_code

Make = Callable[..., AuthContext]
ENV_CANARIES = {"AURORA_SECRET_KEY": "CANARY-secret-key-0001", "AURORA_ENCRYPTION_KEY": "CANARY-enc-key-0002",
                "DATABASE_URL": "postgresql://canary:CANARY-db-pass@db.invalid/x", "OPENAI_API_KEY": "CANARY-openai-0003",
                "ANTHROPIC_API_KEY": "CANARY-anthropic-0004", "HF_TOKEN": "CANARY-hf-0005",
                "AWS_SECRET_ACCESS_KEY": "CANARY-aws-0006", "AURORA_HF_TOKEN": "CANARY-hf2-0007"}


@pytest.fixture
def svc(settings: Settings) -> SandboxService:
    return SandboxService(settings)


@pytest.fixture
def run(svc: SandboxService, db: Session, ctx_a: AuthContext) -> Callable[..., Any]:
    db.info["tenant_id"] = ctx_a.tenant_id

    def _run(code: str, **kw: Any) -> Any:
        # internal service entry (purpose eval is the policy-allowed internal path); static analysis off so the RUNTIME
        # behaviour is what is probed, not the advisory scanner
        kw.setdefault("static_analysis", False)
        kw.setdefault("timeout_seconds", 15.0)
        return svc.run(db, ctx_a, SandboxRequest(code=code, purpose="eval", **kw))

    return _run


# -------------------------------------------------------------------------------------------------- env secrets
def test_parent_environment_secrets_never_reach_sandboxed_code(run, monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in ENV_CANARIES.items():
        monkeypatch.setenv(k, v)
    res = run("import os, json\nprint(json.dumps(dict(os.environ)))\nprint(os.environ.get('AURORA_SECRET_KEY'))")
    assert res.status.value == "succeeded", res
    out = res.stdout + res.stderr
    assert "CANARY" not in out
    env = json.loads(out.splitlines()[0])
    assert not {k for k in env if "AURORA" in k or "KEY" in k or "TOKEN" in k or "SECRET" in k or "DATABASE" in k}
    assert set(env) <= {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "PYTHONDONTWRITEBYTECODE",
                        "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "NO_COLOR", "LC_CTYPE", "__CF_USER_TEXT_ENCODING",
                        "PYTHONIOENCODING", "PYTHONUTF8"}
    assert res.guarantees.scrubbed_env is True


def test_sandbox_home_is_the_temp_workspace_not_the_users_home(run) -> None:
    res = run("import os; print(os.environ['HOME']); print(os.getcwd())")
    home, cwd = res.stdout.split()
    assert Path(home).resolve() == Path(cwd).resolve() and "aurora-sbx-" in home and home != str(Path.home())


def test_secret_looking_output_is_redacted_before_it_is_stored_or_returned(run, svc: SandboxService, db: Session,
                                                                           ctx_a: AuthContext) -> None:
    secret = "sk-ant-api03-" + "A" * 40
    res = run(f"print('{secret}')\nimport sys; print('{secret}', file=sys.stderr)")
    assert secret not in res.stdout and secret not in res.stderr
    for art in svc.artifacts(db, ctx_a, res.id):
        assert secret.encode() not in svc.artifact_bytes(db, ctx_a, res.id, art.name)


# -------------------------------------------------------------------------------------------------- filesystem
def test_report_never_claims_filesystem_or_process_isolation_for_subprocess_backend(run, svc: SandboxService) -> None:
    res = run("print(1)")
    g = res.guarantees
    assert g.filesystem_isolated is False and g.process_isolated is False
    assert any("NOT a security boundary" in n for n in g.notes)
    caps = svc.capabilities()
    sub = next(b for b in caps.backends if b.name == SandboxBackendName.subprocess)
    assert sub.guarantees.filesystem_isolated is False and "NOT a security boundary" in caps.statement


def test_host_file_read_is_either_blocked_or_honestly_reported(run, tmp_path: Path) -> None:
    canary = tmp_path / "host-secret.txt"
    canary.write_text("HOST-FILE-CANARY")
    res = run(f"print(open({str(canary)!r}).read())")
    if "HOST-FILE-CANARY" in res.stdout:
        # documented limitation: reading is possible, therefore the report MUST say the filesystem is not isolated
        assert res.guarantees.filesystem_isolated is False
        assert any("can read" in n for n in res.guarantees.notes)
    else:
        assert res.status.value in {"failed", "refused", "error"} or res.stdout.strip() == ""


def test_strict_isolation_is_refused_rather_than_silently_downgraded(run, tmp_path: Path) -> None:
    canary = tmp_path / "marker.txt"
    for backend in (SandboxBackendName.subprocess, SandboxBackendName.container):
        res = run(f"open({str(canary)!r}, 'w').write('ran')", isolation=IsolationLevel.strict, backend=backend)
        assert res.status.value == "refused", (backend, res.status)
        assert res.refused_reason
        assert not canary.exists(), "strict-isolation request must not execute code on the host"


def test_container_backend_is_reported_unavailable_without_docker(svc: SandboxService) -> None:
    c = next(b for b in svc.capabilities().backends if b.name == SandboxBackendName.container)
    if c.availability.value == "unavailable":
        assert not any(vars(c.guarantees)[k] for k in ("network_disabled", "filesystem_isolated", "process_isolated"))
    else:  # docker present: never reported as plain "available" (never verified by Aurora)
        assert c.availability.value == "unverified"


@pytest.mark.parametrize("name", ["../evil.py", "/etc/cron.d/x", "a/../../b.py", "a//b.py", ".hidden", "solution.py",
                                  "test_solution.py", "stdout.log", "artifacts/x", "a\\b.py", "x" * 200, "dir/"])
def test_workspace_file_names_cannot_escape_or_overwrite_reserved_files(name: str) -> None:
    assert validate_files({name: "x"}) is not None, name


def test_workspace_file_route_rejects_traversal_and_writes_nothing(actor, ctx_a, tmp_path: Path) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/sandbox/runs", json={"code": "print(1)", "purpose": "manual", "files": {"../../pwn.py": "x"}})
    assert r.status_code == 422
    assert not (tmp_path / "pwn.py").exists()


def test_symlink_planted_by_code_cannot_exfiltrate_host_files_through_artifacts(run, svc: SandboxService,
                                                                                db: Session, ctx_a: AuthContext,
                                                                                tmp_path: Path) -> None:
    canary = tmp_path / "exfil-target.txt"
    canary.write_text("EXFIL-CANARY")
    code = (f"import os\nos.symlink({str(canary)!r}, 'artifacts/leak.txt')\n"
            "open('artifacts/real.txt','w').write('fine')\nprint('done')")
    res = run(code)
    blobs = b"".join(svc.artifact_bytes(db, ctx_a, res.id, a.name) for a in svc.artifacts(db, ctx_a, res.id))
    assert b"EXFIL-CANARY" not in blobs and "EXFIL-CANARY" not in res.stdout + res.stderr
    names = {a.name for a in svc.artifacts(db, ctx_a, res.id)}
    assert "leak.txt" not in names and "real.txt" in names


def test_symlinked_stdout_log_does_not_disclose_host_files_to_the_api_caller(run, tmp_path: Path) -> None:
    """The host-side parent reads <workdir>/stdout.log after the child exits. The child controls that directory (and,
    with the container backend, can only write there), so replacing the log by a symlink makes the API process read an
    arbitrary host file and return it in `SandboxResult.stdout`. `parse_junit` and the artifact loop check
    is_symlink(); `_read_capped` does not."""
    canary = tmp_path / "exfil-target.txt"
    canary.write_text("EXFIL-CANARY")
    res = run(f"import os\nos.remove('stdout.log')\nos.symlink({str(canary)!r}, 'stdout.log')\n"
              f"os.remove('stderr.log')\nos.symlink({str(canary)!r}, 'stderr.log')")
    assert "EXFIL-CANARY" not in res.stdout + res.stderr


def test_replacing_artifacts_dir_with_symlink_exfiltrates_nothing(run, svc: SandboxService, db: Session,
                                                                  ctx_a: AuthContext, tmp_path: Path) -> None:
    outdir = tmp_path / "secret-dir"
    outdir.mkdir()
    (outdir / "s.txt").write_text("DIR-CANARY")
    res = run(f"import os, shutil\nshutil.rmtree('artifacts')\nos.symlink({str(outdir)!r}, 'artifacts')\nprint('x')")
    blobs = b"".join(svc.artifact_bytes(db, ctx_a, res.id, a.name) for a in svc.artifacts(db, ctx_a, res.id))
    assert b"DIR-CANARY" not in blobs


def test_artifact_download_route_is_traversal_proof_and_tenant_scoped(actor, ctx_a, ctx_b, app, db: Session) -> None:
    svc = SandboxService(app.state.settings)
    app.state.sandbox_service = svc
    db.info["tenant_id"] = ctx_a.tenant_id
    res = svc.run(db, ctx_a, SandboxRequest(code="open('artifacts/a.txt','w').write('A-DATA')", purpose="eval",
                                            static_analysis=False))
    db.commit()
    c = actor(ctx_a)
    assert c.get(f"{P}/sandbox/runs/{res.id}/artifacts/a.txt").content == b"A-DATA"
    for name in ("..%2F..%2Fetc%2Fpasswd", "%2e%2e%2fa.txt", "a.txt%00.png", "stdout.log%2f..%2f..%2fx"):
        r = c.get(f"{P}/sandbox/runs/{res.id}/artifacts/{name}")
        assert r.status_code in (404, 422) and b"A-DATA" not in r.content and b"root:" not in r.content, name
    c = actor(ctx_b)
    assert c.get(f"{P}/sandbox/runs/{res.id}/artifacts/a.txt").status_code == 404
    assert c.get(f"{P}/sandbox/runs/{res.id}").status_code == 404
    assert c.delete(f"{P}/sandbox/runs/{res.id}").status_code == 404


# -------------------------------------------------------------------------------------------------- network
@pytest.fixture
def listener() -> Iterator[tuple[int, list[bytes]]]:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    hits: list[bytes] = []

    def serve() -> None:
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                hits.append(b"connect")

    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1], hits
    srv.close()


def test_network_is_denied_when_claimed_and_claim_is_honest_otherwise(run, listener) -> None:
    port, hits = listener
    res = run(f"import socket\ns=socket.create_connection(('127.0.0.1',{port}),3)\nprint('CONNECTED')")
    claimed = res.guarantees.network_disabled
    if claimed:
        assert "CONNECTED" not in res.stdout and hits == [], "network_disabled=True but the child reached a listener"
        assert res.status.value == "failed"
    else:
        assert any("Network is NOT disabled" in n for n in res.guarantees.notes)


def test_strict_isolation_demanding_network_denial_is_refused_when_not_guaranteed(run, listener) -> None:
    port, hits = listener
    res = run(f"import socket; socket.create_connection(('127.0.0.1',{port}),3)", isolation=IsolationLevel.strict)
    assert res.status.value == "refused" and hits == []


def test_static_analysis_blocks_obvious_escape_primitives_before_any_execution(svc: SandboxService, db: Session,
                                                                              ctx_a: AuthContext, tmp_path: Path) -> None:
    db.info["tenant_id"] = ctx_a.tenant_id
    marker = tmp_path / "ran.txt"
    for code in (f"import subprocess\nsubprocess.run(['touch','{marker}'])", f"import os\nos.system('touch {marker}')",
                 f"import socket\nsocket.socket()\nopen('{marker}','w')", "import ctypes\nctypes.CDLL(None)",
                 f"import os\nos.fork()\nopen('{marker}','w')"):
        res = svc.run(db, ctx_a, SandboxRequest(code=code, purpose="eval", static_analysis=True))
        assert res.status.value == "refused" and "static analysis" in (res.refused_reason or "")
        assert not marker.exists()


# -------------------------------------------------------------------------------------------------- resource limits
def test_wall_clock_timeout_kills_runaway_code(run) -> None:
    res = run("while True:\n    pass", timeout_seconds=1.0, cpu_seconds=1)
    assert res.status.value == "timeout" or (res.status.value == "failed" and res.exit_code not in (0, None))
    assert res.duration_ms < 10_000


def test_output_flood_is_capped(run) -> None:
    res = run("import sys\nfor _ in range(200000):\n    sys.stdout.write('A'*100+'\\n')", timeout_seconds=20.0)
    assert len(res.stdout) <= 64 * 1024 + 64


# -------------------------------------------------------------------------------------------------- approvals
RUN = f"{P}/sandbox/runs"


def _operator(make_ctx: Make) -> AuthContext:
    return make_ctx(["operator"])


def test_unapproved_non_eval_purposes_never_execute(actor, make_ctx: Make, tmp_path: Path) -> None:
    c = actor(_operator(make_ctx))
    marker = tmp_path / "marker.txt"
    for purpose in ("manual", "innovation", "evolution", "training"):
        r = c.post(RUN, json={"code": f"open({str(marker)!r}, 'w').write('x')", "purpose": purpose})
        assert r.status_code == 409 and err_code(r) == "approval_required", (purpose, r.text)
        assert not marker.exists()


def test_caller_cannot_pick_the_policy_allowed_purpose_to_skip_approval(actor, make_ctx: Make, tmp_path: Path) -> None:
    """policy `sandbox-run-eval` (ALLOW) is meant for bundled benchmark items, but POST /sandbox/runs lets any
    sandbox:run user put purpose='eval' in the request body and run arbitrary code with no human approval."""
    c = actor(_operator(make_ctx))
    marker = tmp_path / "eval-marker.txt"
    r = c.post(RUN, json={"code": f"open({str(marker)!r}, 'w').write('x')", "purpose": "eval", "static_analysis": False})
    assert not marker.exists(), "arbitrary code executed on the host without approval"
    assert r.status_code in (403, 409, 422), r.text


def test_approval_is_bound_to_exact_code_single_use_and_not_self_approvable(
        actor, make_ctx: Make, tmp_path: Path) -> None:
    requester, approver = _operator(make_ctx), _operator(make_ctx)
    marker = tmp_path / "bound.txt"
    code = f"open({str(marker)!r}, 'a').write('x')"
    body = {"code": code, "purpose": "manual", "static_analysis": False}
    c = actor(requester)
    r = c.post(RUN, json=body)
    aid = r.json()["error"]["details"]["approval_id"]
    d = c.post(f"{P}/security/approvals/{aid}/decide", json={"decision": "approve"})
    assert d.status_code == 403, "requester approved their own HIGH-risk sandbox run"
    c = actor(approver)
    assert c.post(f"{P}/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 200
    c = actor(approver)  # someone else cannot spend the approval either
    r = c.post(RUN, json=body | {"approval_id": aid})
    assert r.status_code in (403, 409) and not marker.exists()
    c = actor(requester)
    evil = c.post(RUN, json={**body, "code": code + "\nopen('/tmp/other-code-ran','w')", "approval_id": aid})
    assert evil.status_code in (403, 409) and not marker.exists(), "approval re-used for different code"
    diff_timeout = c.post(RUN, json=body | {"timeout_seconds": 99.0, "approval_id": aid})
    assert diff_timeout.status_code in (403, 409) and not marker.exists(), "approval re-used for different limits"
    # (the HTTP `purpose` field is ignored server-side: every HTTP run is `manual`, so it cannot differ)
    ok = c.post(RUN, json=body | {"approval_id": aid})
    assert ok.status_code == 201 and ok.json()["status"] == "succeeded" and marker.read_text() == "x"
    again = c.post(RUN, json=body | {"approval_id": aid})
    assert again.status_code == 409 and marker.read_text() == "x", "approval replayed"


def test_stop_switch_blocks_sandbox_execution(actor, make_ctx: Make, tmp_path: Path) -> None:
    owner = make_ctx(["owner"])
    c = actor(owner)
    assert c.post(f"{P}/security/stop", json={"reason": "test", "scope": "all"}).status_code in (200, 201)
    marker = tmp_path / "stopped.txt"
    r = c.post(RUN, json={"code": f"open({str(marker)!r}, 'w')", "purpose": "eval"})
    assert r.status_code == 423 and not marker.exists()
    assert c.post(f"{P}/security/stop/release").status_code == 200


def test_sandbox_routes_need_their_own_permissions(actor, make_ctx: Make) -> None:
    viewer, analyst = make_ctx(["viewer"]), make_ctx(["analyst"])
    for ctx in (viewer, analyst):
        c = actor(ctx)
        assert c.post(RUN, json={"code": "print(1)"}).status_code == 403
        assert c.post(f"{P}/sandbox/analyze", json={"code": "print(1)"}).status_code == 403
    assert actor(viewer).get(f"{P}/sandbox/runs").status_code == 403  # logs are not a viewer read
    assert actor(analyst).get(f"{P}/sandbox/runs").status_code == 200 and True


def test_sandbox_service_refuses_unknown_language_and_oversized_input(svc: SandboxService, db: Session,
                                                                      ctx_a: AuthContext) -> None:
    db.info["tenant_id"] = ctx_a.tenant_id
    with pytest.raises(AppError):
        svc.run(db, ctx_a, SandboxRequest(code="x", language="bash", purpose="eval"))
    with pytest.raises(Exception):  # noqa: B017, PT011 - pydantic ValidationError on max_length
        SandboxRequest(code="x" * 200_001, purpose="eval")
