"""Cross-check and VQE-style demo (classical simulation of a hybrid loop)."""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from ..contracts.common import Availability
from ..contracts.quantum_providers import CrossCheckIn, CrossCheckOut, VqeIn, VqeOut
from . import sim
from .providers import QiskitAerProvider

_P = {
    "I": np.eye(2, dtype=complex),
    "X": np.array([[0, 1], [1, 0]], dtype=complex),
    "Y": np.array([[0, -1j], [1j, 0]], dtype=complex),
    "Z": np.array([[1, 0], [0, -1]], dtype=complex),
}


def crosscheck(body: CrossCheckIn) -> CrossCheckOut:
    exact = sim.probabilities(body.circuit)
    aer = QiskitAerProvider()
    if aer.availability() == Availability.unavailable:
        return CrossCheckOut(numpy_probabilities=exact, qiskit_probabilities=None, max_abs_diff=None, agree=None,
                             qiskit_available=False, detail=aer.detail())
    if sim.has_nonterminal_measure(body.circuit):
        return CrossCheckOut(numpy_probabilities=exact, qiskit_probabilities=None, max_abs_diff=None, agree=None,
                             qiskit_available=True, detail="mid-circuit measurement cannot be cross-checked")
    q = aer.probabilities(body.circuit, body.shots, body.seed)
    keys = set(exact) | set(q)
    diff = max(abs(exact.get(k, 0.0) - q.get(k, 0.0)) for k in keys)
    return CrossCheckOut(
        numpy_probabilities=exact, qiskit_probabilities=q, max_abs_diff=float(diff), agree=bool(diff <= body.tolerance),
        qiskit_available=True,
        detail=f"numpy exact probabilities vs qiskit-aer sampled frequencies ({body.shots} shots, seed {body.seed}); simulation only.")


def _pauli_matrix(paulis: str) -> np.ndarray:
    # string index 0 is the leftmost character = highest qubit (little-endian, matches kron order)
    m = np.eye(1, dtype=complex)
    for ch in paulis:
        m = np.kron(m, _P[ch])
    return m


def hamiltonian_matrix(n: int, terms: list[tuple[float, str]]) -> np.ndarray:
    dim = 2**n
    h = np.zeros((dim, dim), dtype=complex)
    for c, p in terms:
        h += c * _pauli_matrix(p)
    return h


def _ansatz(params: np.ndarray, n: int, layers: int) -> np.ndarray:
    state = np.zeros(2**n, dtype=complex)
    state[0] = 1
    k = 0
    for _ in range(layers):
        for q in range(n):
            state = sim.apply_1q(state, sim.rotation("RY", float(params[k])), q, n)
            k += 1
        for q in range(n - 1):
            state = sim.apply_2q(state, "CNOT", q, q + 1, n)
    for q in range(n):
        state = sim.apply_1q(state, sim.rotation("RY", float(params[k])), q, n)
        k += 1
    return state


def vqe(body: VqeIn) -> VqeOut:
    n = body.num_qubits
    for t in body.hamiltonian:
        if len(t.paulis) != n:
            raise ValueError(f"Pauli string {t.paulis!r} length must equal num_qubits={n}")
    h = hamiltonian_matrix(n, [(t.coeff, t.paulis) for t in body.hamiltonian])
    h = (h + h.conj().T) / 2
    exact = float(np.linalg.eigvalsh(h)[0])
    nparams = n * (body.layers + 1)
    rng = np.random.default_rng(body.seed)
    best: tuple[float, np.ndarray, int, list[float]] | None = None
    # a few seeded restarts; the loop below only uses real expectation values <psi|H|psi>
    for _ in range(4):
        hist: list[float] = []

        def energy(p: np.ndarray, hist: list[float] = hist) -> float:
            psi = _ansatz(p, n, body.layers)
            e = float(np.real(np.vdot(psi, h @ psi)))
            hist.append(e)
            return e

        x0 = rng.uniform(-np.pi, np.pi, nparams)
        res = minimize(energy, x0, method="COBYLA", options={"maxiter": body.max_iter, "rhobeg": 0.5})
        if best is None or float(res.fun) < best[0]:
            best = (float(res.fun), np.asarray(res.x), len(hist), hist)
    assert best is not None  # nosec B101 - internal invariant / type narrowing, not a security control
    e, x, iters, hist = best
    err = abs(e - exact)
    return VqeOut(energy=e, exact_ground_energy=exact, abs_error=err, params=[float(v) for v in x], iterations=iters,
                  history=[float(v) for v in hist], converged=bool(err < 1e-3),
                  extras={"ansatz": "RY layers + CNOT chain", "optimizer": "scipy COBYLA", "restarts": 4,
                          "note": "Classical simulation of a hybrid loop; no quantum hardware used."})
