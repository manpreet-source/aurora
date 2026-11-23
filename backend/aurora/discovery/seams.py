"""Seams to optional capabilities. Absent => honest `None` (callers record `unavailable`, never fake output).

* experiments: registry service `discovery_experiments` (an `ExperimentsBackend`), else `aurora.experiments.service`
  when it exposes `create_experiment`, `run_experiment_sync`, `complete_experiment`; else None.
* simulation: registry service `simulation_engine` (sim_core).
* literature: registry plugins of kind `research_source`.
"""

from __future__ import annotations

import importlib
import logging
import uuid
from typing import Any, Protocol

from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..contracts.experiments import CompleteIn, ExperimentCreate
from ..contracts.protocols import PLUGIN_RESEARCH_SOURCE, SERVICE_SIMULATION

log = logging.getLogger("aurora.discovery")
SERVICE_DISCOVERY_EXPERIMENTS = "discovery_experiments"


class ExperimentsBackend(Protocol):
    def create(self, db: Session, ctx: AuthContext, body: ExperimentCreate) -> Any: ...  # has .id
    def run(self, db: Session, ctx: AuthContext, experiment_id: uuid.UUID, seed: int) -> Any: ...  # RunOut-like, synchronous
    def complete(self, db: Session, ctx: AuthContext, experiment_id: uuid.UUID, body: CompleteIn) -> Any: ...


class _ServiceAdapter:
    def __init__(self, mod: Any) -> None:
        self.mod = mod

    def create(self, db: Session, ctx: AuthContext, body: ExperimentCreate) -> Any:
        return self.mod.create_experiment(db, ctx, body)

    def run(self, db: Session, ctx: AuthContext, experiment_id: uuid.UUID, seed: int) -> Any:
        return self.mod.run_experiment_sync(db, ctx, experiment_id, seed=seed)

    def complete(self, db: Session, ctx: AuthContext, experiment_id: uuid.UUID, body: CompleteIn) -> Any:
        return self.mod.complete_experiment(db, ctx, experiment_id, body)


def experiments() -> ExperimentsBackend | None:
    svc = registry.get_service(SERVICE_DISCOVERY_EXPERIMENTS)
    if svc is not None:
        return svc  # type: ignore[no-any-return]
    try:
        mod = importlib.import_module("aurora.experiments.service")
    except Exception:  # noqa: BLE001
        return None
    if all(hasattr(mod, n) for n in ("create_experiment", "run_experiment_sync", "complete_experiment")):
        return _ServiceAdapter(mod)
    return None


def simulation() -> Any | None:
    return registry.get_service(SERVICE_SIMULATION)


def sources(names: list[str]) -> dict[str, Any]:
    found = registry.list_plugins(PLUGIN_RESEARCH_SOURCE)
    return {n: s for n, s in found.items() if not names or n in names}
