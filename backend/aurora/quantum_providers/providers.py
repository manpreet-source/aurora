"""Provider abstraction: numpy statevector (reference), qiskit-aer (local simulator), IBM Quantum (never contacted)."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from importlib import metadata

from ..contracts.common import Availability
from ..contracts.quantum import ALL_GATES, MAX_QUBITS, Circuit
from ..contracts.quantum_providers import ProviderCapabilityOut, ProviderOut
from . import sim

IBM_ENV_VARS = ("QISKIT_IBM_TOKEN", "IBM_QUANTUM_TOKEN")


def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


class Provider(ABC):
    name: str
    mode: str = "simulation"

    @abstractmethod
    def availability(self) -> Availability: ...

    @abstractmethod
    def version(self) -> str | None: ...

    @abstractmethod
    def detail(self) -> str: ...

    def max_qubits(self) -> int | None:
        return MAX_QUBITS

    def gates(self) -> list[str]:
        return sorted(ALL_GATES)

    def credentials_configured(self) -> bool:
        return False

    def info(self) -> ProviderOut:
        return ProviderOut(name=self.name, mode=self.mode, availability=self.availability(),
                           version=self.version(), detail=self.detail())

    def capabilities(self) -> ProviderCapabilityOut:
        avail = self.availability()
        usable = avail in (Availability.available, Availability.simulation)
        return ProviderCapabilityOut(
            name=self.name, mode=self.mode, availability=avail,
            max_qubits=self.max_qubits() if usable else None,
            gates=self.gates() if usable else [],
            credentials_configured=self.credentials_configured(), detail=self.detail())

    def probabilities(self, circuit: Circuit, shots: int, seed: int) -> dict[str, float]:
        raise NotImplementedError(f"{self.name} cannot run circuits here")


class NumpyProvider(Provider):
    name = "numpy_statevector"

    def availability(self) -> Availability:
        return Availability.simulation

    def version(self) -> str | None:
        return _version("numpy")

    def detail(self) -> str:
        return "Classical numpy statevector simulation (exact analytic probabilities). No quantum hardware."

    def probabilities(self, circuit: Circuit, shots: int, seed: int) -> dict[str, float]:
        return sim.probabilities(circuit)


class QiskitAerProvider(Provider):
    name = "qiskit_aer"

    def _aer(self):  # type: ignore[no-untyped-def]
        try:
            from qiskit_aer import AerSimulator
        except Exception:  # noqa: BLE001 - optional dependency, any import failure means unavailable
            return None
        return AerSimulator

    def availability(self) -> Availability:
        return Availability.simulation if self._aer() is not None else Availability.unavailable

    def version(self) -> str | None:
        return _version("qiskit-aer")

    def detail(self) -> str:
        if self._aer() is None:
            return "qiskit-aer is not installed; local Qiskit simulation unavailable."
        return f"Local Qiskit Aer simulator (qiskit {_version('qiskit')}). Simulation, not hardware."

    def build(self, circuit: Circuit):  # type: ignore[no-untyped-def]
        from qiskit import QuantumCircuit

        qc = QuantumCircuit(circuit.num_qubits)
        names = {"H": "h", "X": "x", "Y": "y", "Z": "z", "S": "s", "T": "t", "SDG": "sdg", "TDG": "tdg",
                 "RX": "rx", "RY": "ry", "RZ": "rz", "CNOT": "cx", "CZ": "cz", "SWAP": "swap"}
        for op in circuit.ops:
            if op.gate == "MEASURE":
                continue
            getattr(qc, names[op.gate])(*op.params, *op.targets)
        return qc

    def probabilities(self, circuit: Circuit, shots: int, seed: int) -> dict[str, float]:
        """Sampled frequencies from Aer (shots) with a fixed seed. Terminal MEASUREs are ignored."""
        aer = self._aer()
        if aer is None:
            raise RuntimeError("qiskit-aer unavailable")
        from qiskit import transpile

        qc = self.build(circuit)
        qc.measure_all()
        backend = aer(method="statevector")
        counts = backend.run(transpile(qc, backend), shots=shots, seed_simulator=seed).result().get_counts()
        return {k.replace(" ", ""): v / shots for k, v in sorted(counts.items())}


class IBMProvider(Provider):
    name = "ibm_quantum"
    mode = "hardware"

    def credentials_configured(self) -> bool:
        return any(os.environ.get(v) for v in IBM_ENV_VARS)

    def availability(self) -> Availability:
        # Hardware is never contacted from here: with or without a token we report honestly.
        return Availability.not_configured if not self.credentials_configured() else Availability.unverified

    def version(self) -> str | None:
        return _version("qiskit-ibm-runtime")

    def detail(self) -> str:
        if not self.credentials_configured():
            return "No IBM Quantum credentials configured; real hardware is unavailable."
        return "Credentials present but the IBM adapter is never exercised here (no network); unverified."

    def max_qubits(self) -> int | None:
        return None


def get_providers() -> dict[str, Provider]:
    ps: list[Provider] = [NumpyProvider(), QiskitAerProvider(), IBMProvider()]
    return {p.name: p for p in ps}
