"""quantum (numpy statevector) + quantum_providers (qiskit-aer cross-check, IBM unavailable, VQE demo).

Everything here is classical simulation and is labelled as such by the API; no quantum hardware is contacted. Expected
values are derived analytically in the tests (Bell/GHZ amplitudes, sin^2(theta/2), exact Hamiltonian spectrum via numpy
kron + eigvalsh) so numpy-sim, qiskit-aer and the closed form are three independent sources compared with each other."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from .helpers import API, audit_actions, err_code, ok

BELL = {"num_qubits": 2, "ops": [{"gate": "H", "targets": [0]}, {"gate": "CNOT", "targets": [0, 1]}]}
GHZ3 = {"num_qubits": 3, "ops": [{"gate": "H", "targets": [0]}, {"gate": "CNOT", "targets": [0, 1]}, {"gate": "CNOT", "targets": [1, 2]}]}
THETA = 1.1
ROT = {"num_qubits": 2, "ops": [{"gate": "RY", "targets": [0], "params": [THETA]}, {"gate": "X", "targets": [1]},
                                 {"gate": "H", "targets": [1]}]}


def job(c: TestClient, circuit: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return ok(c.post(f"{API}/quantum/jobs", json={"circuit": circuit, **kw}))


def test_capabilities_are_labelled_simulation_and_hardware_is_unavailable(authed_client: TestClient) -> None:
    c = authed_client
    caps = ok(c.get(f"{API}/quantum/capabilities"))
    assert caps["mode"] == "simulation" and "No quantum hardware is used or implied" in caps["statement"] and caps["max_qubits"] == 16
    assert caps["backends"]["numpy_statevector"] == "simulation"
    assert caps["backends"].get("ibm_quantum", "unavailable") != "available"
    providers = {p["name"]: p for p in ok(c.get(f"{API}/quantum/providers"))}
    assert providers["numpy_statevector"]["mode"] == "simulation"
    assert providers["qiskit_aer"]["mode"] == "simulation" and providers["qiskit_aer"]["availability"] == "simulation"
    assert providers["qiskit_aer"]["version"]  # real installed version reported, not a constant
    ibm = ok(c.get(f"{API}/quantum/providers/ibm_quantum/capabilities"))
    assert ibm["availability"] != "available" and ibm["credentials_configured"] is False  # never contacted without credentials


def test_numpy_simulator_matches_analytic_states(authed_client: TestClient) -> None:
    c = authed_client
    bell = job(c, BELL, shots=2000, seed=11, return_statevector=True)
    r = bell["result"]
    assert bell["state"] == "succeeded" and r["mode"] == "simulation" and r["simulated"] is True and r["backend"] == "numpy_statevector"
    assert r["probabilities"] == pytest.approx({"00": 0.5, "11": 0.5})
    assert sum(r["counts"].values()) == 2000 and set(r["counts"]) <= {"00", "11"}  # sampled outcomes are only the allowed ones
    sv = {i: complex(*a) for i, a in enumerate(r["statevector"])}
    assert sv[0] == pytest.approx(1 / math.sqrt(2)) and sv[3] == pytest.approx(1 / math.sqrt(2)) and abs(sv[1]) < 1e-12
    again = job(c, BELL, shots=2000, seed=11)["result"]
    assert again["counts"] == r["counts"]  # seeded: reproducible
    assert job(c, BELL, shots=2000, seed=12)["result"]["counts"] != r["counts"]
    exact = job(c, BELL, shots=0)["result"]
    assert exact["counts"] is None and exact["shots"] == 0  # analytic only: no sampling claimed
    ghz = job(c, GHZ3, shots=0)["result"]["probabilities"]
    assert ghz == pytest.approx({"000": 0.5, "111": 0.5})
    rot = job(c, ROT, shots=0)["result"]["probabilities"]  # qubit 0: RY(theta)|0>, qubit 1: H X|0> = |->
    p1 = math.sin(THETA / 2) ** 2
    assert rot == pytest.approx({"00": (1 - p1) / 2, "01": p1 / 2, "10": (1 - p1) / 2, "11": p1 / 2})  # little-endian: qubit 0 rightmost
    x = job(c, {"num_qubits": 1, "ops": [{"gate": "X", "targets": [0]}]}, shots=0)["result"]["probabilities"]
    assert x == {"1": 1.0}


def test_mid_circuit_measurement_and_validation_limits(authed_client: TestClient) -> None:
    c = authed_client
    meas = {"num_qubits": 1, "num_clbits": 1, "ops": [{"gate": "H", "targets": [0]}, {"gate": "MEASURE", "targets": [0], "clbit": 0}]}
    r = job(c, meas, shots=500, seed=3)["result"]
    assert r["measured_clbits"] is not None and set(r["measured_clbits"].values()) <= {0, 1}
    bad = [{"num_qubits": 2, "ops": [{"gate": "H", "targets": [5]}]},  # index out of range
           {"num_qubits": 17, "ops": []},  # beyond the documented memory bound
           {"num_qubits": 1, "ops": [{"gate": "FOO", "targets": [0]}]},
           {"num_qubits": 2, "ops": [{"gate": "CNOT", "targets": [0, 0]}]},
           {"num_qubits": 1, "ops": [{"gate": "RX", "targets": [0]}]}]
    for circ in bad:
        assert c.post(f"{API}/quantum/jobs", json={"circuit": circ}).status_code == 422, circ
    assert c.post(f"{API}/quantum/jobs", json={"circuit": BELL, "circuit_id": "00000000-0000-4000-8000-000000000000"}).status_code in (400, 422)
    r = c.post(f"{API}/quantum/jobs", json={"circuit": BELL, "backend": "ibm_quantum"})
    assert r.status_code in (400, 422, 503) and r.status_code != 201  # a hardware backend is refused, never silently simulated


def test_saved_circuit_job_and_history(authed_client: TestClient) -> None:
    c = authed_client
    saved = ok(c.post(f"{API}/quantum/circuits", json={"name": "bell", "circuit": BELL, "description": "entangled pair"}))
    j = ok(c.post(f"{API}/quantum/jobs", json={"circuit_id": saved["id"], "shots": 100, "seed": 1}))
    assert j["circuit_id"] == saved["id"] and j["result"]["probabilities"] == pytest.approx({"00": 0.5, "11": 0.5})
    assert ok(c.get(f"{API}/quantum/jobs/{j['id']}"))["state"] == "succeeded"
    assert [x["id"] for x in ok(c.get(f"{API}/quantum/jobs", params={"state": "succeeded"}))["items"]] == [j["id"]]
    assert c.post(f"{API}/quantum/jobs/{j['id']}/cancel").status_code in (200, 409)  # finished jobs cannot be cancelled
    assert c.delete(f"{API}/quantum/circuits/{saved['id']}").status_code == 204
    assert {"quantum.circuit.create", "quantum.job.submit", "quantum.job.finish", "quantum.circuit.delete"} <= set(audit_actions(c))


def run_isolated(selector: str) -> subprocess.CompletedProcess[str]:
    """Run qiskit_isolated.py cases in a child interpreter (see that file for why)."""
    backend = Path(__file__).resolve().parents[3]
    return subprocess.run(  # noqa: S603 - fixed argv: our own interpreter running a file in this directory
        [sys.executable, "-m", "pytest", str(Path(__file__).with_name("qiskit_isolated.py")), "-k", selector, "-p", "no:cacheprovider",
         "-q", "-x"], cwd=backend, capture_output=True, text=True, timeout=300, check=False,
        env={**os.environ, "PYTHONFAULTHANDLER": "0"})


def test_numpy_vs_qiskit_aer_crosscheck_and_disagreement_detection() -> None:
    """numpy statevector vs qiskit-aer vs closed form for Bell, GHZ and a rotation circuit, in an isolated child process."""
    r = run_isolated("single_client_suite")
    assert r.returncode == 0, f"rc={r.returncode}\n{r.stdout[-2500:]}\n{r.stderr[-1500:]}"


@pytest.mark.xfail(sys.platform == "darwin", strict=True, raises=AssertionError, reason="GAP (environment, macOS only; passes on Linux CI): qiskit 2.6.2 / qiskit-aer 0.18.4 on macOS arm64 + CPython "
                   "3.12 segfaults (SIGSEGV) when circuits are built in a third new thread; POST /quantum/providers/crosscheck runs "
                   "in request worker threads, so repeated use can kill the whole API process. Reproduced without Aurora.")
def test_gap_crosscheck_survives_fresh_request_threads() -> None:
    r = run_isolated("fresh_client_per_case")
    assert r.returncode == 0, f"child interpreter died: rc={r.returncode} (139/-11 = segmentation fault)"


def pauli_matrix(label: str) -> np.ndarray:
    mats = {"I": np.eye(2), "X": np.array([[0, 1], [1, 0]]), "Y": np.array([[0, -1j], [1j, 0]]), "Z": np.diag([1, -1])}
    out = np.array([[1.0]])
    for ch in label:
        out = np.kron(out, mats[ch])
    return out


def test_vqe_demo_converges_to_the_exact_ground_energy(authed_client: TestClient) -> None:
    c = authed_client
    terms = [{"coeff": 1.0, "paulis": "ZZ"}, {"coeff": 0.5, "paulis": "XI"}, {"coeff": 0.5, "paulis": "IX"}]
    exact = float(np.linalg.eigvalsh(sum(t["coeff"] * pauli_matrix(t["paulis"]) for t in terms))[0])  # independent classical reference
    out = ok(c.post(f"{API}/quantum/vqe/demo", json={"num_qubits": 2, "hamiltonian": terms, "layers": 2, "max_iter": 200, "seed": 4}))
    assert out["mode"] == "simulation" and out["simulated"] is True
    assert out["exact_ground_energy"] == pytest.approx(exact, abs=1e-9)  # the module's reference equals ours
    assert out["energy"] >= exact - 1e-9  # variational principle: a trial state can never beat the true ground energy
    assert out["abs_error"] == pytest.approx(out["energy"] - exact, abs=1e-9) and out["abs_error"] < 0.05
    assert out["history"][-1] <= out["history"][0] and out["iterations"] <= 200
    again = ok(c.post(f"{API}/quantum/vqe/demo", json={"num_qubits": 2, "hamiltonian": terms, "layers": 2, "max_iter": 200, "seed": 4}))
    assert again["energy"] == out["energy"]  # seeded
    assert c.post(f"{API}/quantum/vqe/demo", json={"num_qubits": 2, "hamiltonian": [{"coeff": 1, "paulis": "Z"}]}).status_code in (400, 422)  # wrong length


def test_quantum_rbac_and_tenant_isolation(authed_client: TestClient, as_user: Callable[..., None], make_ctx: Callable[..., Any], tenant_b: Any) -> None:
    c = authed_client
    j = job(c, BELL, shots=10)
    saved = ok(c.post(f"{API}/quantum/circuits", json={"name": "b", "circuit": BELL}))
    as_user(make_ctx(permissions={"quantum:read"}))
    assert c.get(f"{API}/quantum/jobs/{j['id']}").status_code == 200
    assert c.post(f"{API}/quantum/jobs", json={"circuit": BELL}).status_code == 403
    assert c.post(f"{API}/quantum/providers/crosscheck", json={"circuit": BELL}).status_code == 403
    assert c.delete(f"{API}/quantum/circuits/{saved['id']}").status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{API}/quantum/jobs/{j['id']}").status_code == 404 and c.get(f"{API}/quantum/circuits/{saved['id']}").status_code == 404
    assert ok(c.get(f"{API}/quantum/jobs"))["items"] == []
    as_user(None)
    assert c.get(f"{API}/quantum/capabilities").status_code == 401 and err_code(c.get(f"{API}/quantum/capabilities")) in {"unauthorized", "auth_unavailable"}
