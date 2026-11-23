"""Sandbox service (registry service `sandbox`). Order: validate -> strict feasibility -> static analysis -> policy gate
(`sandbox.run.<purpose>`, plus `sandbox.strict.<purpose>` for strict isolation; STOP, approvals) -> execute -> persist.
Generated code never runs in the API process and nothing is ever deployed from here."""

from __future__ import annotations

import builtins
import hashlib
import math
import re
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..config import Settings
from ..contracts.common import AuthContext, Page
from ..contracts.sandbox import (
    GuaranteeReport,
    IsolationLevel,
    SandboxArtifactOut,
    SandboxBackendName,
    SandboxBackendOut,
    SandboxCapabilitiesOut,
    SandboxRequest,
    SandboxResult,
    SandboxRunOut,
    SandboxRunStatus,
    StaticAnalysisOut,
)
from ..errors import Forbidden, NotFound, ValidationFailed
from ..ids import new_id
from ..pagination import paginate
from ..security import scanners
from ..security import service as security
from . import analysis
from .backends import (
    ContainerBackend,
    SubprocessBackend,
    strict_shortfalls,
    validate_files,
)
from .models import SandboxArtifact, SandboxRun

STATEMENT = (
    "The subprocess backend is a best-effort convenience, NOT a security boundary: code runs as the same OS user as the API "
    "and can read any file that user can read, INCLUDING .env files and the database (the scrubbed environment only hides inherited variables, not files). It does provide a temp workspace, a scrubbed environment, CPU/file-size "
    "rlimits, a wall-clock timeout with process-group kill and, only where an OS facility passed a live probe, denied "
    "network. It does NOT guarantee filesystem isolation, memory limits on macOS, fork-bomb protection, or untampered "
    "test reports. Static analysis is advisory. Requests demanding strict isolation are refused unless the container "
    "backend (docker) is available; even then it is unverified here. Never run code you would not run yourself."
)
MAX_CONCURRENT_PER_TENANT = 2
ART_CAP = 5 * 1024 * 1024
USER_ART_MAX, USER_ART_BYTES = 20, 1024 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,99}$")
_CT = {".log": "text/plain", ".txt": "text/plain", ".json": "application/json", ".xml": "application/xml",
       ".csv": "text/csv", ".png": "image/png", ".md": "text/plain", ".py": "text/plain"}


def _sha(s: str | None) -> str:
    return hashlib.sha256((s or "").encode()).hexdigest()


class SandboxService:
    """Implements contracts.protocols.Sandbox."""

    def __init__(self, settings: Settings, *, container: ContainerBackend | None = None,
                 subprocess_backend: SubprocessBackend | None = None) -> None:
        self.settings = settings
        self.subprocess = subprocess_backend or SubprocessBackend()
        self.container = container or ContainerBackend()
        self.root = Path(settings.data_dir) / "sandbox_artifacts"
        self._lock = threading.Lock()
        self._active: dict[uuid.UUID, int] = {}

    def backend(self, name: SandboxBackendName) -> SubprocessBackend | ContainerBackend:
        return self.container if name == SandboxBackendName.container else self.subprocess

    # ------------------------------------------------------------ capabilities
    def capabilities(self) -> SandboxCapabilitiesOut:
        c_av = self.container.availability()
        return SandboxCapabilitiesOut(
            backends=[
                SandboxBackendOut(name=SandboxBackendName.subprocess, availability=self.subprocess.availability(),
                                  guarantees=self.subprocess.guarantees(),
                                  detail="best-effort; not a security boundary"),
                SandboxBackendOut(name=SandboxBackendName.container, availability=c_av,
                                  guarantees=self.container.guarantees(), detail=self.container.detail()),
            ],
            languages=["python"], static_tools=analysis.tool_availability(), statement=STATEMENT)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def validate(request: SandboxRequest) -> None:
        if request.language != "python":
            raise ValidationFailed("Only language 'python' is supported", details={"field": "language"})
        err = validate_files(request.files)
        if err:
            raise ValidationFailed(err, details={"field": "files"})

    def _gate(self, db: Session, ctx: AuthContext, request: SandboxRequest, approval_id: uuid.UUID | None) -> None:
        context: dict[str, Any] = {
            "code_sha256": _sha(request.code), "tests_sha256": _sha(request.tests),
            "files_sha256": _sha(repr(sorted(request.files.items()))), "backend": request.backend.value,
            "isolation": request.isolation.value, "timeout_seconds": request.timeout_seconds,
            "cpu_seconds": request.cpu_seconds, "memory_mb": request.memory_mb}
        resource = f"sandbox:{context['code_sha256']}"
        actions = [f"sandbox.run.{request.purpose}"]
        if request.isolation == IsolationLevel.strict:
            actions.append(f"sandbox.strict.{request.purpose}")
        for action in actions:
            if approval_id is not None:
                d = security.evaluate(db, ctx, action, resource, context)
                if d.decision.value == "allow" and d.approval_id is not None and d.approval_id != approval_id:
                    raise Forbidden("Approval does not match this exact run", code="forbidden")
            security.require_allowed(db, ctx, action, resource, context)

    def _refused(self, request: SandboxRequest, g: GuaranteeReport, reason: str,
                 sa: StaticAnalysisOut | None = None) -> SandboxResult:
        return SandboxResult(status=SandboxRunStatus.refused, backend=request.backend,
                             isolation_requested=request.isolation, guarantees=g, refused_reason=reason,
                             static_analysis=sa)

    # ------------------------------------------------------------ run
    def run(self, db: Session, ctx: AuthContext, request: SandboxRequest, *,
            approval_id: uuid.UUID | None = None) -> SandboxRunOut:
        self.validate(request)
        backend = self.backend(request.backend)
        g = backend.guarantees()
        sa: StaticAnalysisOut | None = None
        reason: str | None = None
        if request.isolation == IsolationLevel.strict:
            if backend.availability().value == "unavailable":
                reason = f"strict isolation requested but the {request.backend.value} backend is unavailable"
            elif short := strict_shortfalls(g):
                reason = ("strict isolation requested but the " + request.backend.value +
                          " backend cannot guarantee: " + ", ".join(short))
        if reason is None and request.static_analysis:
            sa = analysis.analyze(request.code, request.tests, request.files)
            if sa.blocked:
                reason = "static analysis found high-severity findings; run blocked"
        # Policy gate runs before any execution; it may raise (approval required / denied / STOP).
        if reason is None:
            self._gate(db, ctx, request, approval_id)
        run_id = new_id()
        if reason is not None:
            result = self._refused(request, g, reason, sa)
            files: list[tuple[str, bytes]] = []
        else:
            with self._lock:
                if self._active.get(ctx.tenant_id, 0) >= MAX_CONCURRENT_PER_TENANT:
                    raise Forbidden("Too many concurrent sandbox runs for this tenant", code="rate_limited")
                self._active[ctx.tenant_id] = self._active.get(ctx.tenant_id, 0) + 1
            try:
                db.commit()  # release the transaction (and SQLite write lock) while the code runs
                result, files = self._execute(request, backend, sa)
            finally:
                with self._lock:
                    self._active[ctx.tenant_id] -= 1
        return self._persist(db, ctx, run_id, request, result, files)

    def _execute(self, request: SandboxRequest, backend: SubprocessBackend | ContainerBackend,
                 sa: StaticAnalysisOut | None) -> tuple[SandboxResult, list[tuple[str, bytes]]]:
        files: list[tuple[str, bytes]] = []
        with tempfile.TemporaryDirectory(prefix="aurora-sbx-") as wd:
            try:
                result = backend.execute(request, wd)
            except Exception as exc:  # noqa: BLE001 - infrastructure failure must not look like a code failure
                result = SandboxResult(status=SandboxRunStatus.error, backend=request.backend,
                                       isolation_requested=request.isolation, guarantees=backend.guarantees(),
                                       stderr=f"sandbox infrastructure error: {type(exc).__name__}")
            root = Path(wd)
            for log in ("stdout.log", "stderr.log", "test-report.xml"):
                p = root / log
                if p.is_file() and not p.is_symlink():
                    with p.open("rb") as fh:
                        raw = fh.read(ART_CAP)
                    if log.endswith(".log"):
                        raw = scanners.redact_secrets(raw.decode("utf-8", errors="replace")).encode()
                    files.append((log, raw))
            adir = root / "artifacts"
            if adir.is_dir() and not adir.is_symlink():
                n = 0
                for p in sorted(adir.iterdir()):
                    if n >= USER_ART_MAX:
                        break
                    if p.is_symlink() or not p.is_file() or not NAME_RE.match(p.name) or p.name in {f[0] for f in files}:
                        continue
                    if p.stat().st_size > USER_ART_BYTES:
                        continue
                    files.append((p.name, p.read_bytes()))
                    n += 1
        result.stdout = scanners.redact_secrets(result.stdout)
        result.stderr = scanners.redact_secrets(result.stderr)
        result.static_analysis = sa
        return result, files

    def _persist(self, db: Session, ctx: AuthContext, run_id: uuid.UUID, request: SandboxRequest,
                 result: SandboxResult, files: list[tuple[str, bytes]]) -> SandboxRunOut:
        now = utcnow()
        result.artifacts = [n for n, _ in files]
        rel_dir = Path(str(ctx.tenant_id)) / str(run_id)
        (self.root / rel_dir).mkdir(parents=True, exist_ok=True)
        for name, data in files:
            (self.root / rel_dir / name).write_bytes(data)
            db.add(SandboxArtifact(tenant_id=ctx.tenant_id, run_id=run_id, name=name, size=len(data),
                                   sha256=hashlib.sha256(data).hexdigest(),
                                   content_type=_CT.get(Path(name).suffix, "application/octet-stream"),
                                   rel_path=str(rel_dir / name)))
        row = SandboxRun(id=run_id, tenant_id=ctx.tenant_id, purpose=request.purpose, status=result.status.value,
                         backend=request.backend.value, isolation=request.isolation.value,
                         code_sha256=_sha(request.code), result=result.model_dump(mode="json"),
                         created_by=ctx.user_id, finished_at=now)
        db.add(row)
        db.flush()
        audit.record(db, ctx, "sandbox.run.execute", resource_type="sandbox_run", resource_id=run_id,
                     outcome="success" if result.status == SandboxRunStatus.succeeded else "failure",
                     details={"status": result.status.value, "purpose": request.purpose,
                              "backend": request.backend.value, "isolation": request.isolation.value,
                              "code_sha256": row.code_sha256, "refused_reason": result.refused_reason})
        db.flush()
        return self.to_out(row)

    # ------------------------------------------------------------ reads
    @staticmethod
    def to_out(r: SandboxRun) -> SandboxRunOut:
        return SandboxRunOut(**{**r.result, "id": r.id, "purpose": r.purpose, "code_sha256": r.code_sha256,
                                "created_by": r.created_by, "created_at": r.created_at, "finished_at": r.finished_at})

    def _get(self, db: Session, ctx: AuthContext, run_id: uuid.UUID) -> SandboxRun:
        r = db.execute(select(SandboxRun).where(SandboxRun.id == run_id, SandboxRun.tenant_id == ctx.tenant_id)
                       ).scalar_one_or_none()
        if r is None:
            raise NotFound("Sandbox run not found")
        return r

    def get(self, db: Session, ctx: AuthContext, run_id: uuid.UUID) -> SandboxRunOut:
        return self.to_out(self._get(db, ctx, run_id))

    def list(self, db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, status: str | None,
             purpose: str | None) -> Page[SandboxRunOut]:
        stmt = select(SandboxRun).where(SandboxRun.tenant_id == ctx.tenant_id)
        if status:
            stmt = stmt.where(SandboxRun.status == status)
        if purpose:
            stmt = stmt.where(SandboxRun.purpose == purpose)
        rows, nxt = paginate(db, stmt, SandboxRun, limit=limit, cursor=cursor)
        return Page[SandboxRunOut](items=[self.to_out(r) for r in rows], next_cursor=nxt)

    def artifacts(self, db: Session, ctx: AuthContext, run_id: uuid.UUID) -> builtins.list[SandboxArtifactOut]:
        self._get(db, ctx, run_id)
        rows = db.execute(select(SandboxArtifact).where(SandboxArtifact.run_id == run_id,
                                                        SandboxArtifact.tenant_id == ctx.tenant_id)
                          .order_by(SandboxArtifact.name)).scalars()
        return [SandboxArtifactOut(name=a.name, size=a.size, sha256=a.sha256, content_type=a.content_type)
                for a in rows]

    def artifact_bytes(self, db: Session, ctx: AuthContext, run_id: uuid.UUID, name: str) -> bytes:
        self._get(db, ctx, run_id)
        a = db.execute(select(SandboxArtifact).where(
            SandboxArtifact.run_id == run_id, SandboxArtifact.tenant_id == ctx.tenant_id,
            SandboxArtifact.name == name)).scalar_one_or_none()
        if a is None:
            raise NotFound("Artifact not found")
        p = (self.root / a.rel_path).resolve()
        if self.root.resolve() not in p.parents or not p.is_file():
            raise NotFound("Artifact content missing")
        data = p.read_bytes()
        if hashlib.sha256(data).hexdigest() != a.sha256:
            raise NotFound("Artifact failed checksum verification")
        return data

    def delete(self, db: Session, ctx: AuthContext, run_id: uuid.UUID) -> None:
        r = self._get(db, ctx, run_id)
        db.execute(delete(SandboxArtifact).where(SandboxArtifact.run_id == run_id,
                                                 SandboxArtifact.tenant_id == ctx.tenant_id))
        db.delete(r)
        shutil.rmtree(self.root / str(ctx.tenant_id) / str(run_id), ignore_errors=True)
        audit.record(db, ctx, "sandbox.run.delete", resource_type="sandbox_run", resource_id=run_id)


def cpu_for(timeout_seconds: float) -> int:
    return max(1, min(120, math.ceil(timeout_seconds)))
