from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest
from aurora.contracts.common import Availability
from aurora.contracts.sandbox import IsolationLevel, SandboxBackendName, SandboxRequest, SandboxRunStatus
from aurora.sandbox import backends
from aurora.sandbox.backends import (
    ContainerBackend,
    SubprocessBackend,
    parse_junit,
    strict_shortfalls,
    validate_files,
)


def test_validate_files() -> None:
    assert validate_files({"a/b.txt": "x"}) is None
    assert validate_files({"../x": "x"}) and validate_files({"/x": "x"}) and validate_files({"test_solution.py": ""})
    assert validate_files({f"f{i}.txt": "" for i in range(51)})


def test_parse_junit_rejects_entities_and_garbage(tmp_path: Path) -> None:
    p = tmp_path / "r.xml"
    p.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><testsuite/>')
    assert parse_junit(p) is None
    p.write_text("not xml")
    assert parse_junit(p) is None
    assert parse_junit(tmp_path / "missing.xml") is None
    p.write_text('<testsuites><testsuite><testcase classname="c" name="t1"/>'
                 '<testcase classname="c" name="t2"><failure message="no"/></testcase>'
                 '<testcase name="t3"><error message="e"/></testcase></testsuite></testsuites>')
    s = parse_junit(p)
    assert s and (s.total, s.passed, s.failed, s.errors) == (3, 1, 1, 1)


def test_forged_or_missing_report_never_counts_as_pass(tmp_path: Path) -> None:
    st, notes = backends.classify(0, False, True, None)
    assert st == SandboxRunStatus.failed and notes


def test_subprocess_network_denied_when_probe_passes(tmp_path: Path) -> None:
    import socket

    backends.network_isolation_prefix.cache_clear()
    prefix = backends.network_isolation_prefix()
    b = SubprocessBackend()
    g = b.guarantees()
    assert g.network_disabled == (prefix is not None)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(2)
    port = srv.getsockname()[1]
    code = (f"import socket\ntry:\n    socket.create_connection(('127.0.0.1', {port}), 2)\n    print('CONNECTED')\n"
            "except OSError:\n    print('BLOCKED')\n")
    r = b.execute(SandboxRequest(code=code), str(tmp_path))
    srv.close()
    assert r.status == SandboxRunStatus.succeeded
    if prefix is None:
        assert "CONNECTED" in r.stdout  # honest: reported network_disabled False and indeed not blocked
        assert any("NOT disabled" in n for n in g.notes)
    else:
        assert "BLOCKED" in r.stdout


def test_network_claim_false_when_no_facility(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backends, "network_isolation_prefix", lambda: None)
    assert SubprocessBackend().guarantees().network_disabled is False


def test_strict_shortfalls() -> None:
    g = SubprocessBackend().guarantees()
    assert "filesystem_isolated" in strict_shortfalls(g) and "process_isolated" in strict_shortfalls(g)
    assert strict_shortfalls(ContainerBackend(docker="/nonexistent/docker").guarantees(True)) == []


def test_container_unavailable_without_docker(tmp_path: Path) -> None:
    c = ContainerBackend(docker="/nonexistent/docker")
    assert c.availability() == Availability.unavailable
    g = c.guarantees()
    assert not any([g.network_disabled, g.filesystem_isolated, g.memory_limit, g.process_isolated])
    r = c.execute(SandboxRequest(code="print(1)", backend=SandboxBackendName.container), str(tmp_path))
    assert r.status == SandboxRunStatus.refused and "unavailable" in (r.refused_reason or "")
    assert r.stdout == "" and not (tmp_path / "solution.py").exists()  # nothing was written/run


@pytest.mark.skipif(os.name != "posix", reason="fake docker is a shell script")
def test_container_command_against_local_stub(tmp_path: Path) -> None:
    """LOCAL STUB docker: proves the command line, not real container isolation."""
    log = tmp_path / "args.txt"
    fake = tmp_path / "docker"
    fake.write_text(f'#!/bin/sh\nif [ "$1" = info ]; then exit 0; fi\necho "$@" > {log}\necho stub-output\nexit 0\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    c = ContainerBackend(docker=str(fake))
    assert c.availability() == Availability.unverified  # never 'available': not verified against a real daemon
    wd = tmp_path / "wd"
    wd.mkdir()
    req = SandboxRequest(code="print(1)", backend=SandboxBackendName.container, isolation=IsolationLevel.strict,
                         memory_mb=128)
    r = c.execute(req, str(wd))
    args = log.read_text()
    for flag in ("--network none", "--read-only", "--cap-drop ALL", "no-new-privileges", "--memory 128m",
                 "--pids-limit", "--pull=never", "--user 65534:65534", "solution.py"):
        assert flag in args
    assert r.status == SandboxRunStatus.succeeded and "stub-output" in r.stdout
    assert any("UNVERIFIED" in n or "never verified" in n for n in r.guarantees.notes)


@pytest.mark.skipif(os.name != "posix", reason="fake docker is a shell script")
def test_container_timeout_kills_via_stub(tmp_path: Path) -> None:
    log = tmp_path / "kill.txt"
    fake = tmp_path / "docker"
    fake.write_text(f'#!/bin/sh\nif [ "$1" = info ]; then exit 0; fi\nif [ "$1" = kill ]; then echo "$@" > {log}; exit 0; fi\n'
                    "sleep 30\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    wd = tmp_path / "wd"
    wd.mkdir()
    r = ContainerBackend(docker=str(fake)).execute(
        SandboxRequest(code="x=1", backend=SandboxBackendName.container, timeout_seconds=1), str(wd))
    assert r.status == SandboxRunStatus.timeout and "kill aurora-sbx-" in log.read_text()


def test_subprocess_sets_requested_rlimits(tmp_path: Path) -> None:
    code = "import resource\nprint(resource.getrlimit(resource.RLIMIT_CPU)[0], resource.getrlimit(resource.RLIMIT_CORE)[0])\n"
    r = SubprocessBackend().execute(SandboxRequest(code=code, cpu_seconds=7), str(tmp_path))
    assert r.stdout.split() == ["7", "0"], (r.stdout, r.stderr, sys.platform)


def test_container_output_is_bounded(tmp_path) -> None:  # noqa: ANN001
    fake = tmp_path / "docker"
    fake.write_text('#!/bin/sh\n[ "$1" = "info" ] && exit 0\n[ "$1" = "kill" ] && exit 0\nexec yes\n')
    fake.chmod(0o755)
    wd = tmp_path / "wd"
    for d in (wd, wd / "artifacts", wd / "tmp"):
        d.mkdir(exist_ok=True)
    c = ContainerBackend(docker=str(fake))
    c.execute(SandboxRequest(code="print(1)", backend=SandboxBackendName.container, timeout_seconds=2), str(wd))
    assert (wd / "stdout.log").stat().st_size <= 16 * 1024 * 1024
