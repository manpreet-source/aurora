from __future__ import annotations

import numpy as np
import pytest
from aurora.contracts.quantum import Circuit
from aurora.quantum_providers import service, sim
from aurora.quantum_providers.providers import QiskitAerProvider

B = "/api/v1/quantum"
BELL = {"num_qubits": 2, "num_clbits": 0, "ops": [{"gate": "H", "targets": [0]}, {"gate": "CNOT", "targets": [0, 1]}]}
aer_ok = QiskitAerProvider().availability().value != "unavailable"


def test_module_loaded(app):
    st = {m.name if hasattr(m, "name") else m["name"]: m for m in app.state.module_status}["quantum_providers"]
    assert (st.status if hasattr(st, "status") else st["status"]) == "loaded"


def test_providers_honest(authed_client):
    r = authed_client.get(f"{B}/providers")
    assert r.status_code == 200
    d = {p["name"]: p for p in r.json()}
    assert d["numpy_statevector"]["availability"] == "simulation"
    assert d["ibm_quantum"]["availability"] in {"not_configured", "unverified"} and d["ibm_quantum"]["mode"] == "hardware"


def test_capabilities(authed_client, monkeypatch):
    monkeypatch.delenv("QISKIT_IBM_TOKEN", raising=False)
    monkeypatch.delenv("IBM_QUANTUM_TOKEN", raising=False)
    r = authed_client.get(f"{B}/providers/ibm_quantum/capabilities").json()
    assert r["availability"] == "not_configured" and r["credentials_configured"] is False
    assert r["gates"] == [] and r["max_qubits"] is None
    r = authed_client.get(f"{B}/providers/numpy_statevector/capabilities").json()
    assert "CNOT" in r["gates"] and r["max_qubits"] == 16
    assert authed_client.get(f"{B}/providers/nope/capabilities").status_code == 404


def test_sim_matches_analytic():
    p = sim.probabilities(Circuit.model_validate(BELL))
    assert p == pytest.approx({"00": 0.5, "11": 0.5})
    c = Circuit.model_validate({"num_qubits": 2, "ops": [{"gate": "X", "targets": [0]}]})
    assert sim.probabilities(c) == {"01": 1.0}  # little-endian: qubit 0 rightmost


@pytest.mark.skipif(not aer_ok, reason="qiskit-aer not installed")
def test_crosscheck_api(authed_client):
    r = authed_client.post(f"{B}/providers/crosscheck", json={"circuit": BELL, "shots": 8192, "seed": 1})
    assert r.status_code == 200
    j = r.json()
    assert j["qiskit_available"] and j["agree"] is True and j["max_abs_diff"] < 0.05


@pytest.mark.skipif(not aer_ok, reason="qiskit-aer not installed")
def test_crosscheck_random_circuits_agree():
    rng = np.random.default_rng(3)
    for _ in range(5):
        n = 3
        ops = []
        for _ in range(12):
            k = rng.integers(0, 4)
            if k == 0:
                ops.append({"gate": str(rng.choice(["H", "X", "Y", "Z", "S", "T", "SDG", "TDG"])), "targets": [int(rng.integers(0, n))]})
            elif k == 1:
                ops.append({"gate": str(rng.choice(["RX", "RY", "RZ"])), "targets": [int(rng.integers(0, n))], "params": [float(rng.uniform(-3, 3))]})
            else:
                a, b = rng.choice(n, 2, replace=False)
                ops.append({"gate": str(rng.choice(["CNOT", "CZ", "SWAP"])), "targets": [int(a), int(b)]})
        c = Circuit.model_validate({"num_qubits": n, "ops": ops})
        # compare exact statevector probabilities (no sampling noise)
        from qiskit.quantum_info import Statevector
        qp = np.abs(Statevector(QiskitAerProvider().build(c)).data) ** 2
        npp = np.abs(sim.statevector(c)) ** 2
        assert np.allclose(qp, npp, atol=1e-9)


def test_crosscheck_midcircuit_measure_not_checked(authed_client):
    c = {"num_qubits": 1, "num_clbits": 1, "ops": [{"gate": "MEASURE", "targets": [0], "clbit": 0}, {"gate": "X", "targets": [0]}]}
    j = authed_client.post(f"{B}/providers/crosscheck", json={"circuit": c}).json()
    if j["qiskit_available"]:
        assert j["agree"] is None and j["qiskit_probabilities"] is None


def test_crosscheck_unavailable(monkeypatch):
    monkeypatch.setattr(QiskitAerProvider, "_aer", lambda self: None)
    from aurora.contracts.quantum_providers import CrossCheckIn
    out = service.crosscheck(CrossCheckIn(circuit=Circuit.model_validate(BELL)))
    assert out.agree is None and out.qiskit_available is False and out.qiskit_probabilities is None


def test_vqe_matches_exact(authed_client):
    h = [{"coeff": 1.0, "paulis": "ZZ"}, {"coeff": 0.5, "paulis": "XI"}, {"coeff": 0.5, "paulis": "IX"}, {"coeff": -0.3, "paulis": "ZI"}]
    r = authed_client.post(f"{B}/vqe/demo", json={"num_qubits": 2, "hamiltonian": h, "layers": 2, "max_iter": 300, "seed": 4})
    assert r.status_code == 200
    j = r.json()
    ref = np.linalg.eigvalsh(service.hamiltonian_matrix(2, [(t["coeff"], t["paulis"]) for t in h]))[0]
    assert j["exact_ground_energy"] == pytest.approx(ref)
    assert j["energy"] >= ref - 1e-9  # variational bound
    assert j["abs_error"] < 0.01 and j["mode"] == "simulation" and j["simulated"] is True
    assert j["history"] and j["iterations"] == len(j["history"]) or j["iterations"] > 0


def test_vqe_deterministic_and_validation(authed_client):
    body = {"num_qubits": 1, "hamiltonian": [{"coeff": 1.0, "paulis": "Z"}, {"coeff": 1.0, "paulis": "X"}], "seed": 2}
    a = authed_client.post(f"{B}/vqe/demo", json=body).json()
    b = authed_client.post(f"{B}/vqe/demo", json=body).json()
    assert a["energy"] == b["energy"] and a["energy"] == pytest.approx(-(2**0.5), abs=1e-3)
    bad = {"num_qubits": 2, "hamiltonian": [{"coeff": 1.0, "paulis": "Z"}]}
    assert authed_client.post(f"{B}/vqe/demo", json=bad).status_code in {400, 422}
    assert authed_client.post(f"{B}/vqe/demo", json={**body, "bogus": 1}).status_code == 422


def test_rbac_and_auth(client, as_user, make_ctx):
    assert client.get(f"{B}/providers").status_code == 401
    as_user(make_ctx(permissions={"quantum:read"}))
    assert client.get(f"{B}/providers").status_code == 200
    r = client.post(f"{B}/providers/crosscheck", json={"circuit": BELL})
    assert r.status_code == 403
    assert client.post(f"{B}/vqe/demo", json={"hamiltonian": [{"coeff": 1, "paulis": "ZZ"}]}).status_code == 403
    as_user(make_ctx(permissions=set()))
    assert client.get(f"{B}/providers/numpy_statevector/capabilities").status_code == 403
