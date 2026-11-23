"""Live probes. Each returns ProbeResult and never raises for an unreachable dependency: it reports it."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess  # nosec B404 - fixed argv, no shell
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..contracts.integrations import IntegrationStatus as S

OLLAMA_URL = "http://127.0.0.1:11434/api/tags"
PROBE_TIMEOUT = 1.0
DOCKER_SOCKETS = ("/var/run/docker.sock", os.path.expanduser("~/.docker/run/docker.sock"))


@dataclass(frozen=True)
class ProbeResult:
    status: S
    detail: str


# Replaceable in tests (httpx.MockTransport). Production: None -> default transport.
_transport: httpx.BaseTransport | None = None


def set_transport(t: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = t


def probe_database(db: Session) -> ProbeResult:
    try:
        db.execute(text("SELECT 1")).scalar_one()
        return ProbeResult(S.connected, f"SELECT 1 succeeded ({db.get_bind().dialect.name})")
    except Exception as exc:  # report, don't hide
        return ProbeResult(S.error, f"Database query failed: {type(exc).__name__}")


def probe_postgres(db: Session, database_url: str) -> ProbeResult:
    if not database_url.startswith(("postgresql", "postgres")):
        return ProbeResult(S.not_configured,
                           f"Dev database is {db.get_bind().dialect.name}; PostgreSQL+pgvector is the production target "
                           "and is not configured")
    r = probe_database(db)
    if r.status != S.connected:
        return r
    try:
        ext = db.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).first()
    except Exception as exc:
        return ProbeResult(S.degraded, f"Connected, pgvector check failed: {type(exc).__name__}")
    if ext is None:
        return ProbeResult(S.degraded, "Connected to PostgreSQL; pgvector extension is not installed")
    return ProbeResult(S.connected, "Connected to PostgreSQL with pgvector")


def probe_ollama(url: str = OLLAMA_URL) -> ProbeResult:
    try:
        with httpx.Client(timeout=PROBE_TIMEOUT, transport=_transport, trust_env=False) as c:
            r = c.get(url)
    except httpx.HTTPError as exc:
        return ProbeResult(S.unavailable, f"Ollama not reachable at {url} ({type(exc).__name__})")
    if r.status_code != 200:
        return ProbeResult(S.error, f"Ollama answered HTTP {r.status_code}")
    try:
        models: Any = r.json().get("models", [])
        n = len(models) if isinstance(models, list) else 0
    except ValueError:
        return ProbeResult(S.degraded, "Ollama answered but returned non-JSON")
    if n == 0:
        return ProbeResult(S.degraded, "Ollama is running but has no models pulled")
    return ProbeResult(S.connected, f"Ollama is running with {n} model(s)")


def probe_redis(url: str | None) -> ProbeResult:
    if not url:
        return ProbeResult(S.not_configured, "AURORA_REDIS_URL is not set; Redis is not used in Phase 1")
    p = urlparse(url)
    if p.scheme not in ("redis", "rediss") or not p.hostname:
        return ProbeResult(S.error, "AURORA_REDIS_URL is not a valid redis:// URL")
    if p.scheme == "rediss":
        return ProbeResult(S.unavailable, "TLS redis probe is not implemented; status cannot be verified")
    try:
        with socket.create_connection((p.hostname, p.port or 6379), timeout=PROBE_TIMEOUT) as s:
            s.settimeout(PROBE_TIMEOUT)
            s.sendall(b"*1\r\n$4\r\nPING\r\n")
            reply = s.recv(64)
    except OSError as exc:
        return ProbeResult(S.unavailable, f"Redis not reachable at {p.hostname}:{p.port or 6379} ({type(exc).__name__})")
    if reply.startswith(b"+PONG"):
        return ProbeResult(S.connected, "Redis answered PING")
    if reply.startswith(b"-NOAUTH"):
        return ProbeResult(S.degraded, "Redis reachable but requires authentication (not tested)")
    return ProbeResult(S.error, "Redis returned an unexpected reply to PING")


def probe_docker() -> ProbeResult:
    binary = shutil.which("docker")
    sock = next((s for s in DOCKER_SOCKETS if os.path.exists(s)), None)
    if binary is None and sock is None:
        return ProbeResult(S.unavailable, "No docker binary or daemon socket found on this machine")
    if binary and sock:
        return ProbeResult(S.connected, "docker binary and daemon socket present (daemon not queried)")
    if binary:
        return ProbeResult(S.degraded, "docker binary found but no daemon socket; daemon likely not running")
    return ProbeResult(S.degraded, "Docker socket found but no docker CLI")


def probe_gpu() -> ProbeResult:
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return ProbeResult(S.unavailable, "No NVIDIA GPU tooling (nvidia-smi) detected; inference is CPU-only")
    try:
        out = subprocess.run([smi, "-L"], capture_output=True, text=True, timeout=3, check=False)  # nosec B603  # noqa: S603
    except (OSError, subprocess.SubprocessError) as exc:
        return ProbeResult(S.error, f"nvidia-smi failed: {type(exc).__name__}")
    lines = [ln for ln in out.stdout.splitlines() if ln.startswith("GPU ")]
    if out.returncode != 0 or not lines:
        return ProbeResult(S.error, "nvidia-smi present but reported no GPUs")
    return ProbeResult(S.connected, f"{len(lines)} NVIDIA GPU(s) detected")
