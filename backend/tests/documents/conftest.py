"""Fixtures: a deferred in-test workflow engine (no background thread) that runs the real documents.ingest handler."""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from aurora.contracts.intelligence import ExecutionContext
from aurora.contracts.tasks import TaskContext
from aurora.documents.task_kinds import KINDS
from aurora.tasks import kinds as task_kinds
from aurora.tasks import service as tasks_service
from aurora.tasks.models import TasksTask
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker


class _Emit:
    def __init__(self, factory: sessionmaker[Session], tenant: uuid.UUID) -> None:
        self.task_id, self._f, self._t = uuid.uuid4(), factory, tenant

    @contextlib.contextmanager
    def session(self) -> Iterator[Session]:
        db = self._f()
        db.info["tenant_id"] = self._t
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def progress(self, value: float, message: str | None = None) -> None: ...
    def log(self, level: str, message: str) -> None: ...
    def step(self, index: int, name: str, status: str = "running", detail: str | None = None) -> None: ...
    def checkpoint(self, data: dict[str, Any]) -> None: ...


class DeferredEngine:
    def __init__(self, app: FastAPI) -> None:
        self.app, self.pending, self.results = app, [], []

    def submit(self, task_id: uuid.UUID) -> None:
        self.pending.append(task_id)

    def run_pending(self) -> list[dict[str, Any]]:
        factory = self.app.state.session_factory
        out = []
        while self.pending:
            tid = self.pending.pop(0)
            with factory() as db:
                t = db.get(TasksTask, tid)
                auth: AuthContext = tasks_service.auth_for(t)
                inp = dict(t.input)
            out.append(KINDS[0].handler(ExecutionContext(auth, task_id=tid), TaskContext(task_id=tid, attempt=1),
                                        inp, _Emit(factory, auth.tenant_id)))  # type: ignore[arg-type]
        self.results += out
        return out


@pytest.fixture
def engine(app: FastAPI, client: TestClient) -> Iterator[DeferredEngine]:
    spec = KINDS[0]
    task_kinds.register_task_kind(task_kinds.TaskKind(
        kind=spec.kind, handler=spec.handler, description=spec.description, input_schema=spec.input_schema,
        input_model=spec.input_model))  # type: ignore[arg-type]
    eng = DeferredEngine(app)
    real = getattr(app.state, "workflow_engine", None)
    app.state.workflow_engine = eng
    yield eng
    app.state.workflow_engine = real
    task_kinds.unregister_task_kind(spec.kind)


@pytest.fixture
def api(authed_client: TestClient, engine: DeferredEngine) -> TestClient:
    return authed_client


@pytest.fixture
def ctx_as(as_user: Callable[[AuthContext | None], None]) -> Callable[[AuthContext], None]:
    return as_user
