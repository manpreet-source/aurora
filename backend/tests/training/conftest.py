"""Registers `training.run` with the task registry for these tests (the production wiring lives in task_wiring)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from aurora.tasks import kinds
from aurora.training.task_kinds import KINDS


@pytest.fixture(autouse=True)
def _training_kinds() -> Iterator[None]:
    for k in KINDS:
        kinds.register_task_kind(kinds.TaskKind(kind=k.kind, handler=k.handler, description=k.description,
                                                input_schema=k.input_schema, risk_level=k.risk_level,
                                                maturity=k.maturity, input_model=k.input_model))
    yield
    for k in KINDS:
        kinds.unregister_task_kind(k.kind)
