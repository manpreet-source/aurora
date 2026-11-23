"""quantum_providers contract: provider abstraction (numpy / qiskit-aer local / IBM unavailable) + VQE-style demo."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from .common import Availability, RequestSchema, Schema
from .quantum import Circuit


class ProviderOut(Schema):
    name: str  # numpy_statevector | qiskit_aer | ibm_quantum
    mode: str  # simulation | hardware
    availability: Availability
    version: str | None = None
    detail: str = ""


class ProviderCapabilityOut(Schema):
    name: str
    mode: str
    availability: Availability
    max_qubits: int | None
    gates: list[str]
    credentials_configured: bool = False  # IBM: always False here; hardware is never contacted without credentials
    detail: str = ""


class CrossCheckIn(RequestSchema):
    circuit: Circuit
    shots: int = Field(default=4096, ge=1, le=200_000)
    seed: int = 0
    tolerance: float = Field(default=0.05, gt=0, le=0.5)


class CrossCheckOut(Schema):
    numpy_probabilities: dict[str, float]
    qiskit_probabilities: dict[str, float] | None  # None when qiskit-aer unavailable
    max_abs_diff: float | None
    agree: bool | None  # None = could not cross-check
    qiskit_available: bool
    detail: str = ""


class PauliTerm(Schema):
    coeff: float
    paulis: str = Field(pattern="^[IXYZ]+$")  # e.g. "ZZ", "XI"; length == num_qubits


class VqeIn(RequestSchema):
    num_qubits: int = Field(default=2, ge=1, le=6)
    hamiltonian: list[PauliTerm] = Field(min_length=1, max_length=50)
    layers: int = Field(default=2, ge=1, le=6)
    max_iter: int = Field(default=100, ge=1, le=500)
    seed: int = 0


class VqeOut(Schema):
    mode: str = "simulation"
    simulated: bool = True
    energy: float
    exact_ground_energy: float  # numpy eigvalsh of the Hamiltonian (classical reference)
    abs_error: float
    params: list[float]
    iterations: int
    history: list[float]
    converged: bool
    extras: dict[str, Any] = Field(default_factory=dict)
