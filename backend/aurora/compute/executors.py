"""Compute executors: a protocol (submit/status/cancel/meter) with hard limits, a real bounded `LocalExecutor`
(subprocess jobs) and a `CloudGpuExecutor` that is *unavailable unless configured* and says exactly what is missing.

Hard limits (every job): max runtime, max spend, auto-stop (a job over either limit is killed by the executor
itself, status `stopped_limit`). Limits are mandatory and clamped to executor ceilings.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess  # nosec B404 - fixed argv supplied by trusted callers, never a shell
import sys
import tempfile
import threading
import time
import uuid
import weakref
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

import httpx

from ..contracts.compute import PlacementDecision, PlacementTarget


class JobState(StrEnum):
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    stopped_limit = "stopped_limit"  # auto-stopped: max runtime or max spend hit


TERMINAL = {JobState.succeeded, JobState.failed, JobState.cancelled, JobState.stopped_limit}


class ExecutorError(Exception):
    pass


class ExecutorUnavailable(ExecutorError):
    """Executor cannot run jobs; `missing` lists exactly what is not configured."""

    def __init__(self, executor: str, missing: list[str]) -> None:
        super().__init__(f"{executor} unavailable: missing {', '.join(missing)}")
        self.executor, self.missing = executor, missing


@dataclass(frozen=True)
class JobLimits:
    max_runtime_seconds: float
    max_spend_usd: float = 0.0
    max_memory_mb: int | None = None
    max_output_bytes: int = 1_000_000

    def __post_init__(self) -> None:
        if self.max_runtime_seconds <= 0 or self.max_spend_usd < 0:
            raise ValueError("max_runtime_seconds must be > 0 and max_spend_usd >= 0")


@dataclass(frozen=True)
class JobSpec:
    argv: list[str]
    limits: JobLimits
    env: Mapping[str, str] | None = None  # replaces the environment entirely (no secret inheritance)
    stdin: bytes | None = None
    label: str = ""


@dataclass(frozen=True)
class Meter:
    wall_seconds: float
    cpu_seconds: float | None  # None when the executor cannot measure it
    max_rss_mb: float | None
    spend_usd: float
    basis: str  # what the numbers are derived from


@dataclass(frozen=True)
class JobStatus:
    job_id: str
    state: JobState
    exit_code: int | None
    reason: str
    meter: Meter
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class Availability:
    available: bool
    missing: list[str] = field(default_factory=list)
    detail: str = ""


@runtime_checkable
class ComputeExecutor(Protocol):
    name: str

    def availability(self) -> Availability: ...
    def submit(self, spec: JobSpec) -> str: ...
    def status(self, job_id: str) -> JobStatus: ...
    def cancel(self, job_id: str) -> JobStatus: ...
    def meter(self, job_id: str) -> Meter: ...


# ------------------------------------------------------------------ local
class _Job:
    def __init__(self, spec: JobSpec) -> None:
        self.spec = spec
        self.started = time.monotonic()
        self.state = JobState.running
        self.reason = "running"
        self.exit_code: int | None = None
        self.wall = 0.0
        self.cpu: float | None = None
        self.rss: float | None = None
        self.cancel = threading.Event()
        self.done = threading.Event()
        self.out = ""
        self.err = ""


def _feed_stdin(stream, data: bytes) -> None:  # noqa: ANN001
    with contextlib.suppress(OSError, ValueError):
        stream.write(data)
    with contextlib.suppress(OSError, ValueError):
        stream.close()


def _limit_preexec(limits: JobLimits):  # noqa: ANN202
    def fn() -> None:  # runs in the child between fork and exec
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (int(limits.max_runtime_seconds) + 1,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (limits.max_output_bytes,) * 2)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if limits.max_memory_mb:
            # RLIMIT_AS is enforced on Linux; macOS largely ignores it (reported in LocalExecutor docs).
            with contextlib.suppress(ValueError, OSError):
                resource.setrlimit(resource.RLIMIT_AS, (limits.max_memory_mb * 1024 * 1024,) * 2)
    return fn


class LocalExecutor:
    """Runs bounded local subprocess jobs. Spend is `cost_per_second_usd * wall` (default 0: local compute is free
    in cash terms, so a max_spend limit only bites if a rate is configured). POSIX only (setrlimit, process groups).
    Memory cap: RLIMIT_AS, enforced on Linux, NOT reliably on macOS; the runtime cap, CPU cap and output cap are."""

    name = "local"

    def __init__(self, *, max_runtime_ceiling: float = 3600.0, cost_per_second_usd: float = 0.0,
                 poll_interval: float = 0.02, max_concurrent: int = 8, keep_finished: int = 256) -> None:
        self.max_concurrent, self.keep_finished = max_concurrent, keep_finished
        self._closed = False
        _LIVE_EXECUTORS.add(self)
        self.ceiling = max_runtime_ceiling
        self.rate = cost_per_second_usd
        self.poll = poll_interval
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()

    def availability(self) -> Availability:
        if os.name != "posix":
            return Availability(False, ["posix platform"], "LocalExecutor needs POSIX process limits")
        return Availability(True, [], "local subprocess executor")

    def submit(self, spec: JobSpec) -> str:
        av = self.availability()
        if not av.available:
            raise ExecutorUnavailable(self.name, av.missing)
        if not spec.argv:
            raise ValueError("argv must not be empty")
        limits = JobLimits(min(spec.limits.max_runtime_seconds, self.ceiling), spec.limits.max_spend_usd,
                           spec.limits.max_memory_mb, spec.limits.max_output_bytes)
        job = _Job(JobSpec(list(spec.argv), limits, spec.env, spec.stdin, spec.label))
        jid = uuid.uuid4().hex
        with self._lock:
            if self._closed:
                raise ExecutorError("executor is shut down")
            if sum(1 for j in self._jobs.values() if not j.done.is_set()) >= self.max_concurrent:
                raise ExecutorError(f"too many concurrent jobs (max {self.max_concurrent})")
            done = [k for k, j in self._jobs.items() if j.done.is_set()]
            for k in done[:max(0, len(done) - self.keep_finished + 1)]:
                del self._jobs[k]  # evict oldest finished jobs (dict keeps insertion order)
            self._jobs[jid] = job
        threading.Thread(target=self._run, args=(job,), name=f"aurora-job-{jid[:8]}", daemon=True).start()
        return jid

    def _spend(self, wall: float) -> float:
        return round(wall * self.rate, 6)

    def _run(self, job: _Job) -> None:
        spec, lim = job.spec, job.spec.limits
        env = dict(spec.env) if spec.env is not None else {"PATH": os.environ.get("PATH", "")}
        with tempfile.TemporaryFile() as fout, tempfile.TemporaryFile() as ferr:
            try:
                proc = subprocess.Popen(  # noqa: S603  # nosec B603
                    spec.argv, stdin=subprocess.PIPE if spec.stdin is not None else subprocess.DEVNULL,
                    stdout=fout, stderr=ferr, env=env, shell=False, start_new_session=True,
                    preexec_fn=_limit_preexec(lim))  # noqa: PLW1509
            except OSError as exc:
                job.wall = time.monotonic() - job.started
                job.state, job.reason, job.err = JobState.failed, f"could not start: {type(exc).__name__}", str(exc)
                job.done.set()
                return
            if spec.stdin is not None and proc.stdin:
                # Feed stdin from a helper thread: a child that never reads must not block limits/cancel checks.
                threading.Thread(target=_feed_stdin, args=(proc.stdin, spec.stdin), daemon=True).start()
            stop: tuple[JobState, str] | None = None
            status = 0
            ru = None
            while True:
                pid, status, ru = os.wait4(proc.pid, os.WNOHANG)
                job.wall = time.monotonic() - job.started
                if pid:
                    break
                if job.cancel.is_set():
                    stop = (JobState.cancelled, "cancelled by caller")
                elif job.wall >= lim.max_runtime_seconds:
                    stop = (JobState.stopped_limit, f"auto-stopped: max runtime {lim.max_runtime_seconds}s reached")
                elif lim.max_spend_usd > 0 and self._spend(job.wall) >= lim.max_spend_usd:
                    stop = (JobState.stopped_limit, f"auto-stopped: max spend ${lim.max_spend_usd} reached")
                if stop:
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    _, status, ru = os.wait4(proc.pid, 0)
                    break
                time.sleep(self.poll)
            proc.returncode = 0  # reaped via wait4; stop Popen from waiting again
            with contextlib.suppress(OSError, ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)  # stray grandchildren
            job.wall = time.monotonic() - job.started
            if ru is not None:
                job.cpu = round(ru.ru_utime + ru.ru_stime, 4)
                job.rss = round(ru.ru_maxrss / (1 if sys.platform == "darwin" else 1024) / 1024, 2)
            cap = min(lim.max_output_bytes, 65536)
            for f, attr in ((fout, "out"), (ferr, "err")):
                f.seek(0)
                setattr(job, attr, f.read(cap).decode("utf-8", "replace"))
            if stop:
                job.state, job.reason = stop
            else:
                code = os.waitstatus_to_exitcode(status)
                job.exit_code = code
                if code == 0:
                    job.state, job.reason = JobState.succeeded, "exit 0"
                elif code < 0 and -code in (signal.SIGXCPU, signal.SIGKILL):
                    job.state, job.reason = JobState.stopped_limit, f"killed by resource limit (signal {-code})"
                else:
                    job.state, job.reason = JobState.failed, f"exit {code}"
        job.done.set()

    def _get(self, job_id: str) -> _Job:
        try:
            return self._jobs[job_id]
        except KeyError:
            raise KeyError(f"unknown job {job_id}") from None

    def meter(self, job_id: str) -> Meter:
        j = self._get(job_id)
        wall = j.wall if j.done.is_set() else time.monotonic() - j.started
        return Meter(round(wall, 4), j.cpu, j.rss, self._spend(wall),
                     "wall clock x configured rate; cpu/rss from wait4 rusage after exit" if j.done.is_set()
                     else "wall clock x configured rate; cpu/rss available after exit")

    def status(self, job_id: str) -> JobStatus:
        j = self._get(job_id)
        return JobStatus(job_id, j.state, j.exit_code, j.reason, self.meter(job_id), j.out, j.err)

    def cancel(self, job_id: str) -> JobStatus:
        j = self._get(job_id)
        j.cancel.set()
        j.done.wait(timeout=5)
        return self.status(job_id)

    def wait(self, job_id: str, timeout: float | None = None) -> JobStatus:
        self._get(job_id).done.wait(timeout)
        return self.status(job_id)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Refuse new jobs and kill every live job's process group (they would otherwise be orphaned)."""
        with self._lock:
            self._closed = True
            jobs = list(self._jobs.values())
        for j in jobs:
            j.cancel.set()
        deadline = time.monotonic() + timeout
        for j in jobs:
            j.done.wait(max(0.0, deadline - time.monotonic()))


_LIVE_EXECUTORS: weakref.WeakSet[LocalExecutor] = weakref.WeakSet()


def shutdown_all() -> None:
    for ex in list(_LIVE_EXECUTORS):
        ex.shutdown()


# ------------------------------------------------------------------ cloud GPU
ENV_ENDPOINT = "AURORA_CLOUD_GPU_ENDPOINT"
ENV_API_KEY = "AURORA_CLOUD_GPU_API_KEY"
ENV_PRICE = "AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD"


class CloudGpuExecutor:
    """Explicitly unavailable unless ALL of `AURORA_CLOUD_GPU_ENDPOINT` (http/https), `AURORA_CLOUD_GPU_API_KEY` and
    `AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD` (> 0, needed to meter spend) are set. When configured it speaks a minimal
    generic job API (POST /jobs, GET /jobs/{id}, DELETE /jobs/{id}) that is Aurora's own convention, NOT any vendor's
    API; it has only ever been exercised against a local stub, never a real GPU provider. Redirects are not followed.
    """

    name = "cloud_gpu"

    def __init__(self, endpoint: str | None = None, api_key: str | None = None, price_per_hour_usd: float | None = None,
                 *, transport: httpx.BaseTransport | None = None) -> None:
        self.endpoint = (endpoint or "").strip().rstrip("/")
        self._key = api_key or ""
        self.price = price_per_hour_usd
        self._transport = transport

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **kw) -> CloudGpuExecutor:  # noqa: ANN003
        e = os.environ if env is None else env
        price: float | None
        try:
            price = float(e.get(ENV_PRICE, "")) if e.get(ENV_PRICE) else None
        except ValueError:
            price = None
        return cls(e.get(ENV_ENDPOINT), e.get(ENV_API_KEY), price, **kw)

    def availability(self) -> Availability:
        missing: list[str] = []
        if not self.endpoint:
            missing.append(ENV_ENDPOINT)
        elif not self.endpoint.startswith(("http://", "https://")):
            missing.append(f"{ENV_ENDPOINT} (must be http/https)")
        if not self._key:
            missing.append(ENV_API_KEY)
        if not self.price or self.price <= 0:
            missing.append(f"{ENV_PRICE} (> 0; required to meter and cap spend)")
        if missing:
            return Availability(False, missing, "cloud GPU executor is not configured")
        return Availability(True, [], "configured; never verified against a real GPU provider by Aurora's tests")

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=15.0, transport=self._transport, follow_redirects=False,
                            headers={"Authorization": f"Bearer {self._key}"})

    def _require(self) -> None:
        av = self.availability()
        if not av.available:
            raise ExecutorUnavailable(self.name, av.missing)

    def _spend(self, seconds: float) -> float:
        return round(seconds * (self.price or 0.0) / 3600.0, 6)

    def _call(self, method: str, path: str, *, what: str, attempts: int = 1, body: bool = True, **kw) -> dict:  # noqa: ANN003
        """One HTTP call, every failure mapped to ExecutorError; returns the JSON object body."""
        last = "unknown error"
        for _ in range(max(1, attempts)):
            try:
                with self._client() as c:
                    r = c.request(method, f"{self.endpoint}{path}", **kw)
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__}"
                continue
            if r.status_code >= 300:
                raise ExecutorError(f"cloud {what} failed (HTTP {r.status_code})")
            if not body:
                return {}
            try:
                d = r.json()
            except ValueError:
                raise ExecutorError(f"cloud {what} returned a non-JSON body") from None
            if not isinstance(d, dict):
                raise ExecutorError(f"cloud {what} returned an unexpected payload shape")
            return d
        raise ExecutorError(f"cloud {what} failed: transport error ({last})")

    def _parse(self, job_id: str, d: dict) -> JobStatus:  # noqa: ANN401
        try:
            state = JobState(d.get("state", ""))
        except (ValueError, TypeError):
            state = JobState.failed
            d = {**d, "reason": f"unrecognised remote state {d.get('state')!r}"}
        try:
            wall = max(0.0, float(d.get("wall_seconds") or 0.0))
        except (ValueError, TypeError):
            raise ExecutorError("cloud status returned an invalid wall_seconds") from None
        code = d.get("exit_code")
        return JobStatus(job_id, state, code if isinstance(code, int) else None,
                         str(d.get("reason") or state.value),
                         Meter(wall, None, None, self._spend(wall), "remote-reported wall seconds x configured price"),
                         str(d.get("stdout") or ""), str(d.get("stderr") or ""))

    def submit(self, spec: JobSpec) -> str:
        self._require()
        lim = spec.limits
        if lim.max_spend_usd <= 0:
            raise ValueError("cloud jobs require max_spend_usd > 0")
        if self._spend(lim.max_runtime_seconds) > lim.max_spend_usd:  # runtime cap alone must respect the spend cap
            lim = JobLimits(lim.max_spend_usd * 3600.0 / (self.price or 1.0), lim.max_spend_usd,
                            lim.max_memory_mb, lim.max_output_bytes)
        body = {"argv": spec.argv, "label": spec.label, "max_runtime_seconds": lim.max_runtime_seconds,
                "max_spend_usd": lim.max_spend_usd}
        # One key for the call and its single retry: a timed-out submit must not create a second billable job.
        d = self._call("POST", "/jobs", what="submit", attempts=2, json=body,
                       headers={"Idempotency-Key": uuid.uuid4().hex})
        if "id" not in d:
            raise ExecutorError("cloud submit failed: response has no job id")
        return str(d["id"])

    def status(self, job_id: str) -> JobStatus:
        self._require()
        return self._parse(job_id, self._call("GET", f"/jobs/{job_id}", what="status"))

    def cancel(self, job_id: str) -> JobStatus:
        self._require()
        self._call("DELETE", f"/jobs/{job_id}", what="cancel", attempts=3, body=False)
        return self.status(job_id)

    def meter(self, job_id: str) -> Meter:
        return self.status(job_id).meter


# ------------------------------------------------------------------ selection
def cloud_executor_available(env: Mapping[str, str] | None = None) -> bool:
    return CloudGpuExecutor.from_env(env).availability().available


def select_executor(decision: PlacementDecision, *, local: LocalExecutor | None = None,
                    cloud: CloudGpuExecutor | None = None) -> ComputeExecutor:
    """Executor for a placement decision. queue/deny have no executor (caller waits / refuses)."""
    if decision.target == PlacementTarget.local:
        return local or LocalExecutor()
    if decision.target == PlacementTarget.cloud:
        c = cloud or CloudGpuExecutor.from_env()
        av = c.availability()
        if not av.available:
            raise ExecutorUnavailable(c.name, av.missing)
        return c
    raise ExecutorError(f"placement target {decision.target.value!r} has no executor: {decision.reason}")
