"""Seam to eval_bench. Resolution order: registry service `eval_port` (any provider, e.g. a test stub), then an adapter
over `aurora.eval_bench.service`. When neither is usable callers get an honest 503 `unavailable`; nothing is faked."""

from __future__ import annotations

import inspect
import uuid
from typing import Any, Protocol

from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..contracts.eval_bench import CompareRunsIn, CompareRunsOut, EvalRunCreate, EvalRunOut
from ..errors import Unavailable

SERVICE_EVAL_PORT = "eval_port"


class EvalPort(Protocol):
    def supports_candidate_override(self) -> bool: ...
    def start_run(self, db: Session, ctx: AuthContext, body: EvalRunCreate, *,
                  candidate: dict[str, Any] | None = None) -> EvalRunOut: ...
    def get_run(self, db: Session, ctx: AuthContext, run_id: uuid.UUID) -> EvalRunOut | None: ...
    def compare(self, db: Session, ctx: AuthContext, a: uuid.UUID, b: uuid.UUID) -> CompareRunsOut: ...
    def list_runs(self, db: Session, ctx: AuthContext, *, limit: int) -> list[EvalRunOut]: ...


class _EvalBenchAdapter:
    """Thin adapter over eval_bench.service by documented-name lookup; any missing function => unavailable."""

    def __init__(self, svc: Any) -> None:
        self.svc = svc

    def _fn(self, *names: str) -> Any:
        for n in names:
            f = getattr(self.svc, n, None)
            if callable(f):
                return f
        raise Unavailable(f"eval_bench service does not expose any of {names}", code="unavailable")

    def supports_candidate_override(self) -> bool:
        try:
            return "candidate_override" in inspect.signature(self._fn("create_run", "start_run")).parameters
        except (TypeError, ValueError):
            return False

    def start_run(self, db: Session, ctx: AuthContext, body: EvalRunCreate, *,
                  candidate: dict[str, Any] | None = None) -> EvalRunOut:
        fn = self._fn("create_run", "start_run")
        if candidate is not None:
            if not self.supports_candidate_override():
                raise Unavailable("eval_bench cannot evaluate a candidate override", code="unavailable")
            return fn(db, ctx, body, candidate_override=candidate)  # type: ignore[no-any-return]
        return fn(db, ctx, body)  # type: ignore[no-any-return]

    def get_run(self, db: Session, ctx: AuthContext, run_id: uuid.UUID) -> EvalRunOut | None:
        try:
            return self._fn("get_run_out", "get_run")(db, ctx, run_id)  # type: ignore[no-any-return]
        except Exception as exc:  # noqa: BLE001
            if getattr(exc, "status_code", None) == 404:
                return None
            raise

    def compare(self, db: Session, ctx: AuthContext, a: uuid.UUID, b: uuid.UUID) -> CompareRunsOut:
        return self._fn("compare_runs", "compare")(db, ctx, CompareRunsIn(run_a=a, run_b=b))  # type: ignore[no-any-return]

    def list_runs(self, db: Session, ctx: AuthContext, *, limit: int) -> list[EvalRunOut]:
        res = self._fn("list_runs")(db, ctx, limit=limit, cursor=None, state=None)
        rows = res[0] if isinstance(res, tuple) else getattr(res, "items", res)
        return list(rows)


def resolve() -> EvalPort | None:
    port = registry.get_service(SERVICE_EVAL_PORT)
    if port is not None:
        return port  # type: ignore[no-any-return]
    try:
        from ..eval_bench import service as svc
    except ImportError:
        return None
    return _EvalBenchAdapter(svc)


def require() -> EvalPort:
    port = resolve()
    if port is None:
        raise Unavailable("Evaluation (eval_bench) is not available; no benchmark was run", code="unavailable")
    return port
