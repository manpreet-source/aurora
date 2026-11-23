"""Execution backends: SubprocessBackend (best-effort, NOT a security boundary) and ContainerBackend (docker CLI).

Every result carries a GuaranteeReport in which `False` means NOT guaranteed. Nothing here runs in the API process.
"""

from __future__ import annotations

import contextlib
import functools
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess  # noqa: S404 - this module IS the sandbox launcher  # nosec B404 - subprocess used with fixed argv only
import sys
import time
from pathlib import Path
from typing import Any

from ..contracts.common import Availability
from ..contracts.sandbox import (
    GuaranteeReport,
    IsolationLevel,
    RunTestSummary,
    SandboxBackendName,
    SandboxRequest,
    SandboxResult,
    SandboxRunStatus,
)

LOG_CAP = 64 * 1024  # inline stdout/stderr in the result; full logs are stored as artifacts
FSIZE_LIMIT = 16 * 1024 * 1024  # RLIMIT_FSIZE: also bounds log files
REPORT_CAP = 2 * 1024 * 1024
FILE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-/]{0,127}$")
RESERVED = {"solution.py", "test_solution.py", "stdout.log", "stderr.log"}
AUTOLOAD_NAMES = {"conftest.py", "sitecustomize.py", "usercustomize.py", "pytest.ini", "tox.ini", "setup.cfg",
                  "pyproject.toml"}  # auto-loaded by pytest/python: never accepted as workspace files
MAX_FILES, MAX_FILES_BYTES = 50, 1_000_000

_LAUNCH = (
    "import os,resource,sys\n"
    "cpu,fsize,nofile,mem=(int(x) for x in sys.argv[1:5])\n"
    "def lim(r,v):\n"
    "    try: resource.setrlimit(r,(v,v))\n"
    "    except (ValueError,OSError): pass\n"
    "lim(resource.RLIMIT_CPU,cpu); lim(resource.RLIMIT_FSIZE,fsize); lim(resource.RLIMIT_NOFILE,nofile)\n"
    "lim(resource.RLIMIT_CORE,0)\n"
    "if mem: lim(resource.RLIMIT_AS,mem)\n"
    "os.execv(sys.argv[5],sys.argv[5:])\n"
)
_NET_PROBE = ("import socket,sys\n"
              "try: socket.create_connection(('127.0.0.1',int(sys.argv[1])),2)\n"
              "except OSError: sys.exit(0)\n"
              "sys.exit(1)\n")


def validate_files(files: dict[str, str]) -> str | None:
    """Return an error message for unsafe workspace file names/sizes, else None."""
    if len(files) > MAX_FILES:
        return f"too many files (max {MAX_FILES})"
    if sum(len(v.encode()) for v in files.values()) > MAX_FILES_BYTES:
        return "files too large"
    for name in files:
        if not FILE_RE.match(name) or ".." in name.split("/") or name.endswith("/") or "//" in name:
            return f"unsafe file name: {name!r}"
        if name in RESERVED or name.startswith("artifacts") or name.startswith("."):
            return f"reserved file name: {name!r}"
        base = name.rsplit("/", 1)[-1]
        if base in AUTOLOAD_NAMES or base.endswith(".pth"):
            return f"reserved file name (auto-loaded by python/pytest): {name!r}"
    return None


def write_workspace(request: SandboxRequest, workdir: str) -> None:
    root = Path(workdir)
    (root / "solution.py").write_text(request.code, encoding="utf-8")
    if request.tests:
        (root / "test_solution.py").write_text(request.tests, encoding="utf-8")
    for name, text in request.files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    (root / "artifacts").mkdir(exist_ok=True)
    (root / "tmp").mkdir(exist_ok=True)


def scrubbed_env(workdir: str) -> dict[str, str]:
    """Nothing from the parent environment is inherited (no keys, tokens, DB URLs)."""
    tmp = str(Path(workdir) / "tmp")
    return {"PATH": "/usr/bin:/bin", "HOME": workdir, "TMPDIR": tmp, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "NO_COLOR": "1"}


def _read_capped(path: Path, cap: int) -> str:
    try:  # O_NOFOLLOW: hostile code may replace the log by a symlink to a host file; refuse to follow it
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as fh:
            return fh.read(cap).decode("utf-8", errors="replace")
    except OSError:
        return ""


def parse_junit(path: Path) -> RunTestSummary | None:
    """Parse the pytest junit report. NOTE: hostile code can forge this file (documented non-guarantee)."""
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > REPORT_CAP:
            return None
        data = path.read_bytes()
        if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
            return None
        from defusedxml import ElementTree as ET  # noqa: N817 - missing defusedxml => no summary (never unsafe parse)
        root = ET.fromstring(data)
    except Exception:  # noqa: BLE001 - malformed/forged report => no summary
        return None
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    s = RunTestSummary()
    for suite in suites:
        for tc in suite.iter("testcase"):
            s.total += 1
            kind, msg = "passed", ""
            for child in tc:
                if child.tag in ("failure", "error", "skipped"):
                    kind = {"failure": "failed", "error": "error", "skipped": "skipped"}[child.tag]
                    msg = str(child.get("message", ""))[:300]
                    break
            if kind == "passed":
                s.passed += 1
            elif kind == "failed":
                s.failed += 1
            elif kind == "error":
                s.errors += 1
            if len(s.details) < 100:
                s.details.append({"name": f"{tc.get('classname', '')}.{tc.get('name', '')}".strip("."),
                                  "status": kind, "message": msg})
    return s


def classify(rc: int | None, timed_out: bool, has_tests: bool, tests: RunTestSummary | None) -> tuple[SandboxRunStatus, list[str]]:
    notes: list[str] = []
    if timed_out:
        return SandboxRunStatus.timeout, notes
    if rc != 0:
        return SandboxRunStatus.failed, notes
    if has_tests:
        if tests is None:
            return SandboxRunStatus.failed, ["no valid test report was produced; not counted as a pass"]
        if tests.failed or tests.errors or tests.total == 0:
            return SandboxRunStatus.failed, notes
    return SandboxRunStatus.succeeded, notes


@functools.lru_cache(maxsize=1)
def network_isolation_prefix() -> tuple[str, ...] | None:
    """Command prefix that denies network for the child, or None. Verified by an actual connect probe (never assumed)."""
    candidates: list[list[str]] = []
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists():
        candidates.append(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"])
    if sys.platform.startswith("linux"):
        unshare = shutil.which("unshare")
        if unshare:
            candidates.append([unshare, "-rn"])
    if not candidates:
        return None
    srv = socket.socket()
    try:
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        port = srv.getsockname()[1]
        for prefix in candidates:
            try:
                p = subprocess.run([*prefix, sys.executable, "-I", "-c", _NET_PROBE, str(port)],  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                                   capture_output=True, timeout=15, check=False, env={"PATH": "/usr/bin:/bin"})
            except (OSError, subprocess.SubprocessError):
                continue
            if p.returncode == 0:
                return tuple(prefix)
    finally:
        srv.close()
    return None


def _kill_group(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
        os.killpg(pid, signal.SIGKILL)


def _command(request: SandboxRequest, report: str) -> list[str]:
    if request.tests:
        return ["-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", f"--junitxml={report}", "-o",
                "addopts=", "--rootdir=.", "test_solution.py"]
    return ["solution.py"]


_CONTAINER_TMPFS = "/tmp:rw,size=64m"  # noqa: S108  # nosec B108 - a path inside the container, not on the host


class SubprocessBackend:
    """Temp workspace + scrubbed env + rlimits + wall timeout + process-group kill (+ network deny when verified)."""

    name = SandboxBackendName.subprocess.value

    def availability(self) -> Availability:
        return Availability.available if os.name == "posix" else Availability.unavailable

    def guarantees(self) -> GuaranteeReport:
        posix = os.name == "posix"
        net = network_isolation_prefix() is not None
        notes = [
            "NOT a security boundary: the code runs as the same OS user and can read (and write) any host file that user can.",
            "Filesystem is NOT isolated; the temp workspace is only the working directory.",
            "RLIMIT_NPROC is not set: fork bombs are not prevented (the process group is killed at timeout).",
            "Static analysis is advisory and trivially evadable; it is not a control.",
            "Test results come from a report written by the same process that runs untrusted code and can be forged.",
        ]
        if sys.platform.startswith("linux"):
            notes.append("Memory limit via RLIMIT_AS (address space, not RSS).")
        else:
            notes.append(f"RLIMIT_AS is not enforced on {sys.platform}: memory limit NOT guaranteed.")
        notes.append("Network denied via OS facility (verified by a connect probe)." if net else
                     "Network is NOT disabled: no usable OS facility (sandbox-exec/unshare) passed the probe here.")
        return GuaranteeReport(scrubbed_env=True, temp_workspace=True, cpu_time_limit=posix,
                               memory_limit=sys.platform.startswith("linux"), wall_timeout=True,
                               network_disabled=net, filesystem_isolated=False, process_isolated=False, notes=notes)

    def execute(self, request: SandboxRequest, workdir: str) -> SandboxResult:
        g = self.guarantees()
        if os.name != "posix":
            return SandboxResult(status=SandboxRunStatus.refused, backend=SandboxBackendName.subprocess,
                                 isolation_requested=request.isolation, guarantees=g,
                                 refused_reason="subprocess backend requires a POSIX OS")
        write_workspace(request, workdir)
        report = f".rpt_{secrets.token_hex(8)}.xml"
        py = sys.executable
        mem = request.memory_mb * 1024 * 1024 if g.memory_limit else 0
        cmd = [py, "-I", "-c", _LAUNCH, str(request.cpu_seconds), str(FSIZE_LIMIT), "64", str(mem), py, "-I", "-B",
               *_command(request, report)]
        prefix = network_isolation_prefix()
        if prefix:
            cmd = [*prefix, *cmd]
        out, err = Path(workdir) / "stdout.log", Path(workdir) / "stderr.log"
        timed_out, rc = False, None
        t0 = time.monotonic()
        try:
            with out.open("wb") as fo, err.open("wb") as fe:
                proc = subprocess.Popen(cmd, cwd=workdir, env=scrubbed_env(workdir), stdin=subprocess.DEVNULL,  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                                        stdout=fo, stderr=fe, start_new_session=True)
                try:
                    rc = proc.wait(timeout=request.timeout_seconds)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    _kill_group(proc.pid)
                    rc = proc.wait()
                finally:
                    _kill_group(proc.pid)  # stragglers
        except OSError as exc:
            return SandboxResult(status=SandboxRunStatus.error, backend=SandboxBackendName.subprocess,
                                 isolation_requested=request.isolation, guarantees=g, stderr=f"launch failed: {exc}")
        dur = (time.monotonic() - t0) * 1000
        tests = parse_junit(Path(workdir) / report) if request.tests else None
        if request.tests and (Path(workdir) / report).exists():
            shutil.move(str(Path(workdir) / report), str(Path(workdir) / "test-report.xml"))
        status, notes = classify(rc, timed_out, bool(request.tests), tests)
        if notes:
            g.notes.extend(notes)
        return SandboxResult(status=status, backend=SandboxBackendName.subprocess, isolation_requested=request.isolation,
                             guarantees=g, exit_code=rc, stdout=_read_capped(out, LOG_CAP), stderr=_read_capped(err, LOG_CAP),
                             duration_ms=round(dur, 2), timed_out=timed_out, tests=tests)


def _cap_file_size() -> None:
    """preexec for the docker CLI: host stdout/stderr log files cannot exceed FSIZE_LIMIT."""
    import resource

    resource.setrlimit(resource.RLIMIT_FSIZE, (FSIZE_LIMIT, FSIZE_LIMIT))


class ContainerBackend:
    """docker CLI backend. `unavailable` when docker is missing/daemon unreachable. Never exercised against a real docker
    daemon by Aurora's tests (local stub only), hence availability `unverified` when docker responds."""

    name = SandboxBackendName.container.value
    IMAGE = "python:3.12-slim"  # must already be present locally (--pull=never); pytest must exist in it for tests

    def __init__(self, docker: str | None = None) -> None:
        self._docker = docker

    def _bin(self) -> str | None:
        return self._docker or shutil.which("docker")

    def _info(self) -> tuple[Availability, str]:
        exe = self._bin()
        if exe is None:
            return Availability.unavailable, "docker CLI not found on PATH"
        try:
            p = subprocess.run([exe, "info"], capture_output=True, timeout=10, check=False)  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
        except (OSError, subprocess.SubprocessError) as exc:
            return Availability.unavailable, f"docker CLI failed: {exc}"
        if p.returncode != 0:
            return Availability.unavailable, "docker daemon not reachable"
        return Availability.unverified, "docker responded; container isolation never verified by Aurora tests against a real daemon"

    def availability(self) -> Availability:
        return self._info()[0]

    def detail(self) -> str:
        return self._info()[1]

    def guarantees(self, available: bool | None = None) -> GuaranteeReport:
        ok = self.availability() != Availability.unavailable if available is None else available
        notes = ["Intended: --network none, read-only rootfs, caps dropped, no-new-privileges, memory/pids limits, "
                 "non-root user. Provided by the docker daemon, UNVERIFIED here."] if ok else \
                ["Container backend unavailable: nothing is guaranteed because nothing can run."]
        return GuaranteeReport(scrubbed_env=ok, temp_workspace=ok, cpu_time_limit=ok, memory_limit=ok, wall_timeout=ok,
                               network_disabled=ok, filesystem_isolated=ok, process_isolated=ok, notes=notes)

    def build_command(self, request: SandboxRequest, workdir: str, name: str, report: str) -> list[str]:
        exe = self._bin() or "docker"
        mem = f"{request.memory_mb}m"
        return [exe, "run", "--rm", "--pull=never", "--name", name, "--network", "none", "--read-only",
                "--tmpfs", _CONTAINER_TMPFS, "--log-opt", "max-size=1m", "--memory", mem, "--memory-swap", mem, "--cpus", "1", "--pids-limit", "128",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
                "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",  # noqa: S108
                "-v", f"{workdir}:/work:rw", "-w", "/work", self.IMAGE, "python", "-I", "-B", *_command(request, report)]

    def execute(self, request: SandboxRequest, workdir: str) -> SandboxResult:
        avail, detail = self._info()
        if avail == Availability.unavailable:
            return SandboxResult(status=SandboxRunStatus.refused, backend=SandboxBackendName.container,
                                 isolation_requested=request.isolation, guarantees=self.guarantees(False),
                                 refused_reason=f"container backend unavailable: {detail}")
        g = self.guarantees(True)
        write_workspace(request, workdir)
        with contextlib.suppress(OSError):
            for p in (workdir, str(Path(workdir) / "artifacts"), str(Path(workdir) / "tmp")):
                os.chmod(p, 0o777)  # noqa: S103  # nosec B103 - private temp workspace; container runs as nobody and must write logs/artifacts
        report = f".rpt_{secrets.token_hex(8)}.xml"
        cname = f"aurora-sbx-{secrets.token_hex(6)}"
        cmd = self.build_command(request, workdir, cname, report)
        out, err = Path(workdir) / "stdout.log", Path(workdir) / "stderr.log"
        timed_out, rc = False, None
        t0 = time.monotonic()
        try:
            with out.open("wb") as fo, err.open("wb") as fe:
                proc = subprocess.Popen(cmd, cwd=workdir, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                                        stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, start_new_session=True,
                                        preexec_fn=_cap_file_size)  # noqa: PLW1509 - bounds host log files
                try:
                    rc = proc.wait(timeout=request.timeout_seconds)
                    if rc < 0:  # CLI died by signal (e.g. SIGXFSZ on the size cap): make sure the container stops
                        with contextlib.suppress(OSError, subprocess.SubprocessError):
                            subprocess.run([self._bin() or "docker", "kill", cname], capture_output=True,  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                                           timeout=10, check=False)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    with contextlib.suppress(OSError, subprocess.SubprocessError):
                        subprocess.run([self._bin() or "docker", "kill", cname], capture_output=True,  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                                       timeout=10, check=False)
                    _kill_group(proc.pid)
                    rc = proc.wait()
        except OSError as exc:
            return SandboxResult(status=SandboxRunStatus.error, backend=SandboxBackendName.container,
                                 isolation_requested=request.isolation, guarantees=g, stderr=f"launch failed: {exc}")
        dur = (time.monotonic() - t0) * 1000
        tests = parse_junit(Path(workdir) / report) if request.tests else None
        if request.tests and (Path(workdir) / report).exists():
            shutil.move(str(Path(workdir) / report), str(Path(workdir) / "test-report.xml"))
        status, notes = classify(rc, timed_out, bool(request.tests), tests)
        g.notes.append(detail)
        g.notes.extend(notes)
        g.notes.append("Host log files are capped at 16 MiB; the /work bind mount has no disk quota (not enforced).")
        return SandboxResult(status=status, backend=SandboxBackendName.container, isolation_requested=request.isolation,
                             guarantees=g, exit_code=rc, stdout=_read_capped(out, LOG_CAP), stderr=_read_capped(err, LOG_CAP),
                             duration_ms=round(dur, 2), timed_out=timed_out, tests=tests)


REQUIRED_FOR_STRICT = ("network_disabled", "filesystem_isolated", "process_isolated", "memory_limit", "wall_timeout",
                       "cpu_time_limit")


def strict_shortfalls(g: GuaranteeReport) -> list[str]:
    return [k for k in REQUIRED_FOR_STRICT if not getattr(g, k)]


def is_strict(request: Any) -> bool:
    return request.isolation == IsolationLevel.strict
