"""Exact numpy statevector simulator. Bit order is little-endian: qubit 0 is the rightmost bit of a bitstring.

Mid-circuit MEASURE is handled by exact branching (<= MAX_MEASURE measurements), so probabilities are exact, not estimated.
Counts are a seeded multinomial sample of those probabilities."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..contracts.common import Availability
from ..contracts.quantum import SIM_MODE, Circuit, GateOp, QuantumResult

MAX_MEASURE = 10
_R = 1 / math.sqrt(2)
FIXED: dict[str, np.ndarray] = {
    "H": np.array([[_R, _R], [_R, -_R]], dtype=complex),
    "X": np.array([[0, 1], [1, 0]], dtype=complex),
    "Y": np.array([[0, -1j], [1j, 0]], dtype=complex),
    "Z": np.array([[1, 0], [0, -1]], dtype=complex),
    "S": np.array([[1, 0], [0, 1j]], dtype=complex),
    "SDG": np.array([[1, 0], [0, -1j]], dtype=complex),
    "T": np.array([[1, 0], [0, np.exp(1j * math.pi / 4)]], dtype=complex),
    "TDG": np.array([[1, 0], [0, np.exp(-1j * math.pi / 4)]], dtype=complex),
}


def rotation(gate: str, theta: float) -> np.ndarray:
    c, s = math.cos(theta / 2), math.sin(theta / 2)
    if gate == "RX":
        return np.array([[c, -1j * s], [-1j * s, c]], dtype=complex)
    if gate == "RY":
        return np.array([[c, -s], [s, c]], dtype=complex)
    return np.array([[np.exp(-1j * theta / 2), 0], [0, np.exp(1j * theta / 2)]], dtype=complex)  # RZ


def _ax(n: int, q: int) -> int:
    return n - 1 - q  # C-order reshape: axis 0 is the most significant bit


def _apply_1q(psi: np.ndarray, n: int, u: np.ndarray, q: int) -> np.ndarray:
    ax = _ax(n, q)
    out = np.tensordot(u, psi, axes=([1], [ax]))
    return np.moveaxis(out, 0, ax)


def _apply_op(psi: np.ndarray, n: int, op: GateOp) -> np.ndarray:
    g = op.gate
    if g in FIXED:
        return _apply_1q(psi, n, FIXED[g], op.targets[0])
    if g in ("RX", "RY", "RZ"):
        return _apply_1q(psi, n, rotation(g, op.params[0]), op.targets[0])
    a, b = op.targets
    psi = psi.copy()
    ia, ib = _ax(n, a), _ax(n, b)
    sl: list[slice | int] = [slice(None)] * n
    if g == "CZ":
        sl[ia], sl[ib] = 1, 1
        psi[tuple(sl)] *= -1
    elif g == "CNOT":  # a = control, b = target: flip target where control == 1
        sl[ia] = 1
        sub = psi[tuple(sl)]
        tb = ib - (1 if ib > ia else 0)
        psi[tuple(sl)] = np.flip(sub, axis=tb)
    elif g == "SWAP":
        psi = np.swapaxes(psi, ia, ib).copy()
    return psi


def _fmt(i: int, width: int) -> str:
    return format(i, f"0{width}b") if width else ""


@dataclass
class _Branch:
    weight: float
    psi: np.ndarray
    clbits: int


def _run_branches(c: Circuit) -> list[_Branch]:
    n = c.num_qubits
    if sum(1 for o in c.ops if o.gate == "MEASURE") > MAX_MEASURE:
        raise ValueError(f"at most {MAX_MEASURE} MEASURE operations are supported (exact branching)")
    psi = np.zeros((2,) * n, dtype=complex)
    psi[(0,) * n] = 1.0
    branches = [_Branch(1.0, psi, 0)]
    for op in c.ops:
        if op.gate != "MEASURE":
            for b in branches:
                b.psi = _apply_op(b.psi, n, op)
            continue
        nxt: list[_Branch] = []
        ax = _ax(n, op.targets[0])
        for b in branches:
            for bit in (0, 1):
                part = np.take(b.psi, bit, axis=ax)
                p = float(np.vdot(part, part).real)
                if p <= 1e-14:
                    continue
                new = np.zeros_like(b.psi)
                idx: list[slice | int] = [slice(None)] * n
                idx[ax] = bit
                new[tuple(idx)] = part / math.sqrt(p)
                cl = (b.clbits & ~(1 << op.clbit)) | (bit << op.clbit)  # type: ignore[operator]
                nxt.append(_Branch(b.weight * p, new, cl))
        branches = nxt
    return branches


def simulate(c: Circuit, *, shots: int, seed: int, return_statevector: bool = False, backend: str = "numpy_statevector"
             ) -> QuantumResult:
    n = c.num_qubits
    branches = _run_branches(c)
    measured = any(o.gate == "MEASURE" for o in c.ops)
    if measured:  # distribution over the classical register
        width = c.num_clbits
        probs_map: dict[int, float] = {}
        for b in branches:
            probs_map[b.clbits] = probs_map.get(b.clbits, 0.0) + b.weight
        keys = sorted(probs_map)
        p = np.array([probs_map[k] for k in keys])
    else:
        width = n
        vec = branches[0].psi.reshape(-1)
        full = np.abs(vec) ** 2
        keys = [int(i) for i in np.nonzero(full > 1e-12)[0]]
        p = full[keys]
    p = p / p.sum()
    probabilities = {_fmt(k, width): float(v) for k, v in zip(keys, p, strict=True)}
    rng = np.random.default_rng(seed)
    counts: dict[str, int] | None = None
    if shots > 0:
        draw = rng.multinomial(shots, p)
        counts = {_fmt(k, width): int(m) for k, m in zip(keys, draw, strict=True) if m}
    measured_clbits: dict[str, int] | None = None
    if measured:
        pick = keys[int(rng.choice(len(keys), p=p))]
        measured_clbits = {str(i): (pick >> i) & 1 for i in range(c.num_clbits)}
    sv = None
    if return_statevector and not measured:
        sv = [(float(z.real), float(z.imag)) for z in branches[0].psi.reshape(-1)]
    return QuantumResult(mode=SIM_MODE, simulated=True, backend=backend, num_qubits=n, shots=shots, seed=seed,
                         probabilities=probabilities, counts=counts, statevector=sv, measured_clbits=measured_clbits)


class NumpyStatevectorBackend:
    name = "numpy_statevector"
    mode = "simulation"

    def availability(self) -> Availability:
        return Availability.simulation

    def max_qubits(self) -> int | None:
        from ..contracts.quantum import MAX_QUBITS

        return MAX_QUBITS

    def run(self, circuit: Circuit, *, shots: int, seed: int, return_statevector: bool = False) -> QuantumResult:
        return simulate(circuit, shots=shots, seed=seed, return_statevector=return_statevector, backend=self.name)
