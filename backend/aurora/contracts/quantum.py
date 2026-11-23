"""quantum contract: circuit schema + numpy statevector simulator jobs. ALWAYS labelled simulation."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, model_validator

from .common import Availability, RequestSchema, Schema

MAX_QUBITS = 16  # numpy statevector memory bound (2^16 complex128 = 1 MiB); documented, enforced
SIM_MODE = "simulation"

SINGLE_QUBIT_GATES = frozenset({"H", "X", "Y", "Z", "S", "T", "SDG", "TDG"})
ROTATION_GATES = frozenset({"RX", "RY", "RZ"})  # one param (radians)
TWO_QUBIT_GATES = frozenset({"CNOT", "CZ", "SWAP"})
ALL_GATES = SINGLE_QUBIT_GATES | ROTATION_GATES | TWO_QUBIT_GATES | {"MEASURE"}


class GateOp(Schema):
    gate: str  # one of ALL_GATES (case-insensitive, normalised upper)
    targets: list[int] = Field(min_length=1, max_length=2)  # qubit indices; CNOT/CZ = [control, target]; MEASURE = [qubit]
    params: list[float] = Field(default_factory=list, max_length=1)
    clbit: int | None = None  # MEASURE only

    @model_validator(mode="after")
    def _check(self) -> GateOp:
        g = self.gate.upper()
        if g not in ALL_GATES:
            raise ValueError(f"unknown gate {self.gate!r}")
        self.gate = g
        need_t = 2 if g in TWO_QUBIT_GATES else 1
        if len(self.targets) != need_t:
            raise ValueError(f"{g} needs {need_t} target(s)")
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("duplicate target qubits")
        if (g in ROTATION_GATES) != (len(self.params) == 1):
            raise ValueError(f"{g} {'needs exactly one' if g in ROTATION_GATES else 'takes no'} param")
        return self


class Circuit(Schema):
    num_qubits: int = Field(ge=1, le=MAX_QUBITS)
    num_clbits: int = Field(default=0, ge=0, le=MAX_QUBITS)
    ops: list[GateOp] = Field(max_length=2000)

    @model_validator(mode="after")
    def _bounds(self) -> Circuit:
        for op in self.ops:
            if any(t < 0 or t >= self.num_qubits for t in op.targets):
                raise ValueError(f"{op.gate}: qubit index out of range")
            if op.gate == "MEASURE" and (op.clbit is None or not 0 <= op.clbit < self.num_clbits):
                raise ValueError("MEASURE needs a valid clbit")
        return self


class CircuitCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    circuit: Circuit
    description: str = Field(default="", max_length=2000)


class CircuitOut(Schema):
    id: uuid.UUID
    name: str
    circuit: Circuit
    description: str
    created_by: uuid.UUID
    created_at: datetime


class JobState(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class QuantumJobCreate(RequestSchema):
    circuit_id: uuid.UUID | None = None
    circuit: Circuit | None = None  # exactly one of circuit_id / circuit
    shots: int = Field(default=1024, ge=0, le=1_000_000)  # 0 = analytic probabilities only
    seed: int = 0
    backend: str = "numpy_statevector"
    return_statevector: bool = False


class QuantumResult(Schema):
    mode: str = SIM_MODE
    simulated: bool = True
    backend: str
    num_qubits: int
    shots: int
    seed: int
    probabilities: dict[str, float]  # bitstring (qubit 0 = rightmost, little-endian) -> probability, nonzero entries only
    counts: dict[str, int] | None = None  # sampled with the seed (None when shots == 0)
    statevector: list[tuple[float, float]] | None = None  # [(re, im)] when requested and no mid-circuit measurement
    measured_clbits: dict[str, int] | None = None


class QuantumJobOut(Schema):
    id: uuid.UUID
    circuit_id: uuid.UUID | None
    state: JobState
    backend: str
    shots: int
    seed: int
    result: QuantumResult | None
    error: str | None = None
    task_id: uuid.UUID | None = None
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class QuantumCapabilitiesOut(Schema):
    mode: str = SIM_MODE
    max_qubits: int = MAX_QUBITS
    gates: list[str]
    backends: dict[str, Availability]
    statement: str = "Results come from a classical numpy statevector simulation. No quantum hardware is used or implied."


class BackendRunOut(Schema):
    """Return type of QuantumBackend.run (see protocols)."""

    result: QuantumResult
    extras: dict[str, Any] = Field(default_factory=dict)
