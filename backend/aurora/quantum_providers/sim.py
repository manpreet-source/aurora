"""Self-contained numpy statevector reference simulator (little-endian: qubit 0 = rightmost bit)."""

from __future__ import annotations

import numpy as np

from ..contracts.quantum import ROTATION_GATES, Circuit

_S2 = 1 / np.sqrt(2)
_FIXED: dict[str, np.ndarray] = {
    "H": np.array([[_S2, _S2], [_S2, -_S2]], dtype=complex),
    "X": np.array([[0, 1], [1, 0]], dtype=complex),
    "Y": np.array([[0, -1j], [1j, 0]], dtype=complex),
    "Z": np.array([[1, 0], [0, -1]], dtype=complex),
    "S": np.array([[1, 0], [0, 1j]], dtype=complex),
    "SDG": np.array([[1, 0], [0, -1j]], dtype=complex),
    "T": np.array([[1, 0], [0, np.exp(1j * np.pi / 4)]], dtype=complex),
    "TDG": np.array([[1, 0], [0, np.exp(-1j * np.pi / 4)]], dtype=complex),
}


def rotation(gate: str, theta: float) -> np.ndarray:
    c, s = np.cos(theta / 2), np.sin(theta / 2)
    if gate == "RX":
        return np.array([[c, -1j * s], [-1j * s, c]], dtype=complex)
    if gate == "RY":
        return np.array([[c, -s], [s, c]], dtype=complex)
    return np.array([[np.exp(-1j * theta / 2), 0], [0, np.exp(1j * theta / 2)]], dtype=complex)


def apply_1q(state: np.ndarray, mat: np.ndarray, q: int, n: int) -> np.ndarray:
    t = state.reshape([2] * n)
    ax = n - 1 - q  # little-endian
    t = np.moveaxis(np.tensordot(mat, t, axes=([1], [ax])), 0, ax)
    return t.reshape(-1)


def apply_2q(state: np.ndarray, gate: str, a: int, b: int, n: int) -> np.ndarray:
    idx = np.arange(2**n)
    ba, bb = (idx >> a) & 1, (idx >> b) & 1
    out = state.copy()
    if gate == "CNOT":  # a = control, b = target
        sel = ba == 1
        out[idx[sel]] = state[idx[sel] ^ (1 << b)]
    elif gate == "CZ":
        out[(ba == 1) & (bb == 1)] *= -1
    else:  # SWAP
        sel = ba != bb
        out[idx[sel]] = state[idx[sel] ^ (1 << a) ^ (1 << b)]
    return out


def has_nonterminal_measure(circuit: Circuit) -> bool:
    measured: set[int] = set()
    for op in circuit.ops:
        if op.gate == "MEASURE":
            measured.add(op.targets[0])
        elif measured & set(op.targets):
            return True
    return False


def statevector(circuit: Circuit) -> np.ndarray:
    """Final statevector, ignoring (terminal) MEASURE ops. Caller must reject non-terminal measurements."""
    n = circuit.num_qubits
    state = np.zeros(2**n, dtype=complex)
    state[0] = 1
    for op in circuit.ops:
        if op.gate == "MEASURE":
            continue
        if op.gate in ROTATION_GATES:
            state = apply_1q(state, rotation(op.gate, op.params[0]), op.targets[0], n)
        elif op.gate in _FIXED:
            state = apply_1q(state, _FIXED[op.gate], op.targets[0], n)
        else:
            state = apply_2q(state, op.gate, op.targets[0], op.targets[1], n)
    return state


def probabilities(circuit: Circuit) -> dict[str, float]:
    n = circuit.num_qubits
    p = np.abs(statevector(circuit)) ** 2
    return {format(i, f"0{n}b"): float(v) for i, v in enumerate(p) if v > 1e-12}
