"""Experiments: registry, runs, immutable completed records, datasets + versions, progress data.

Executor plugin contract (registry kind `experiment_executor`, name = Experiment.executor):

    fn(experiment: dict, config: dict, seed: int, check: Callable[[], None]) -> dict

returns {"results": {...measured values...}, "simulated": bool, "code_ref": str | None}. `check()` raises on cancel.
Run results are only ever written from an executor's return value; nothing is invented by this module.
"""
