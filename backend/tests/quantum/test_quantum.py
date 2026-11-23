from __future__ import annotations

import math
import uuid

import numpy as np
import pytest
from aurora.contracts.quantum import Circuit, GateOp
from aurora.quantum.simulator import simulate
from pydantic import ValidationError

B = "/api/v1/quantum"


def op(g, *t, p=None, cl=None):
    return {"gate": g, "targets": list(t), "params": [] if p is None else [p], "clbit": cl}


def circ(n, ops, ncl=0):
    return {"num_qubits": n, "num_clbits": ncl, "ops": ops}


def sim(n, ops, ncl=0, shots=0, seed=0, sv=True):
    return simulate(Circuit.model_validate(circ(n, ops, ncl)), shots=shots, seed=seed, return_statevector=sv)


def vec(r):
    return np.array([complex(a, b) for a, b in r.statevector])


def test_bell_state():
    r = sim(2, [op("H", 0), op("CNOT", 0, 1)])
    assert r.mode == "simulation" and r.simulated
    assert np.allclose(vec(r), [1 / math.sqrt(2), 0, 0, 1 / math.sqrt(2)])
    assert set(r.probabilities) == {"00", "11"}


def test_ghz_and_bit_order():
    r = sim(3, [op("H", 0), op("CNOT", 0, 1), op("CNOT", 1, 2)])
    assert set(r.probabilities) == {"000", "111"}
    # little-endian: X on qubit 0 gives rightmost bit
    assert sim(3, [op("X", 0)]).probabilities == {"001": 1.0}
    assert sim(3, [op("X", 2)]).probabilities == {"100": 1.0}
    # CNOT control above target and below target
    assert sim(3, [op("X", 2), op("CNOT", 2, 0)]).probabilities == {"101": 1.0}
    assert sim(3, [op("X", 0), op("CNOT", 0, 2)]).probabilities == {"101": 1.0}


def test_single_qubit_gates_analytic():
    assert np.allclose(vec(sim(1, [op("Y", 0)])), [0, 1j])
    assert np.allclose(vec(sim(1, [op("H", 0), op("S", 0)])), [1 / math.sqrt(2), 1j / math.sqrt(2)])
    assert np.allclose(vec(sim(1, [op("X", 0), op("T", 0)])), [0, np.exp(1j * math.pi / 4)])
    assert np.allclose(vec(sim(1, [op("H", 0), op("T", 0), op("TDG", 0), op("H", 0)])), [1, 0])
    assert np.allclose(vec(sim(1, [op("RX", 0, p=math.pi)])), [0, -1j])
    assert np.allclose(vec(sim(1, [op("RY", 0, p=math.pi / 2)])), [1 / math.sqrt(2), 1 / math.sqrt(2)])
    assert np.allclose(vec(sim(1, [op("H", 0), op("RZ", 0, p=math.pi)])), [-1j / math.sqrt(2), 1j / math.sqrt(2)])


def test_cz_swap():
    assert np.allclose(vec(sim(2, [op("X", 0), op("X", 1), op("CZ", 0, 1)])), [0, 0, 0, -1])
    assert sim(3, [op("X", 0), op("SWAP", 0, 2)]).probabilities == {"100": 1.0}


def test_grover_two_qubits_finds_marked():
    # marked |11>: one iteration is exact
    ops = [op("H", 0), op("H", 1), op("CZ", 0, 1),
           op("H", 0), op("H", 1), op("X", 0), op("X", 1), op("CZ", 0, 1), op("X", 0), op("X", 1), op("H", 0), op("H", 1)]
    r = sim(2, ops, shots=500, seed=1)
    assert r.probabilities["11"] == pytest.approx(1.0)
    assert r.counts == {"11": 500}


def test_grover_three_qubits_probability():
    # marked |101>; optimal 2 iterations -> p = sin^2(5*asin(1/sqrt(8))) ~ 0.9453
    # CCZ via the standard H/T/CNOT decomposition; oracle = X-conjugated CCZ
    def ccz():
        return [op("CNOT", 1, 2), op("TDG", 2), op("CNOT", 0, 2), op("T", 2), op("CNOT", 1, 2), op("TDG", 2),
                op("CNOT", 0, 2), op("T", 1), op("T", 2), op("CNOT", 0, 1), op("T", 0), op("TDG", 1), op("CNOT", 0, 1)]

    def oracle(bits):
        x = [op("X", q) for q in range(3) if not (bits >> q) & 1]
        return x + ccz() + x

    def diffusion():
        h = [op("H", q) for q in range(3)]
        x = [op("X", q) for q in range(3)]
        return h + x + ccz() + x + h

    ops = [op("H", q) for q in range(3)] + 2 * (oracle(0b101) + diffusion())
    r = sim(3, ops, sv=False)
    expected = math.sin(5 * math.asin(1 / math.sqrt(8))) ** 2
    assert r.probabilities["101"] == pytest.approx(expected, abs=1e-9)
    assert max(r.probabilities, key=r.probabilities.get) == "101"


def test_sampling_seeded_and_statistical():
    c = [op("H", 0)]
    a, b = sim(1, c, shots=2000, seed=7, sv=False), sim(1, c, shots=2000, seed=7, sv=False)
    assert a.counts == b.counts and sum(a.counts.values()) == 2000
    assert sim(1, c, shots=2000, seed=8, sv=False).counts != a.counts
    assert abs(a.counts["0"] / 2000 - 0.5) < 0.05
    assert sim(1, c, shots=0).counts is None


def test_measurement_exact_branching():
    # Bell then measure both into clbits: perfectly correlated
    r = sim(2, [op("H", 0), op("CNOT", 0, 1), op("MEASURE", 0, cl=0), op("MEASURE", 1, cl=1)], ncl=2, shots=300, seed=3)
    assert set(r.probabilities) == {"00", "11"} and r.probabilities["00"] == pytest.approx(0.5)
    assert r.statevector is None and set(r.measured_clbits) == {"0", "1"}
    assert r.measured_clbits["0"] == r.measured_clbits["1"]
    # deterministic: X then measure into clbit 1
    assert sim(1, [op("X", 0), op("MEASURE", 0, cl=1)], ncl=2).probabilities == {"10": 1.0}


def test_schema_validation():
    for bad in [circ(1, [op("CNOT", 0, 0)]), circ(1, [op("H", 3)]), circ(1, [op("FOO", 0)]),
                circ(1, [op("RX", 0)]), circ(1, [op("MEASURE", 0)]), circ(17, [])]:
        with pytest.raises(ValidationError):
            Circuit.model_validate(bad)
    assert GateOp(gate="h", targets=[0]).gate == "H"


# ---- HTTP ------------------------------------------------------------------------------------------------------
BELL = circ(2, [op("H", 0), op("CNOT", 0, 1)])


def test_capabilities_labelled(authed_client):
    j = authed_client.get(f"{B}/capabilities").json()
    assert j["mode"] == "simulation" and j["backends"]["numpy_statevector"] == "simulation"
    assert "No quantum hardware" in j["statement"] and "CNOT" in j["gates"]


def test_circuit_crud_and_job(authed_client):
    c = authed_client.post(f"{B}/circuits", json={"name": "bell", "circuit": BELL})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert authed_client.get(f"{B}/circuits/{cid}").json()["circuit"]["ops"][0]["gate"] == "H"
    assert len(authed_client.get(f"{B}/circuits").json()["items"]) == 1
    r = authed_client.post(f"{B}/jobs", json={"circuit_id": cid, "shots": 200, "seed": 5, "return_statevector": True})
    assert r.status_code == 201, r.text
    j = r.json()
    assert j["state"] == "succeeded" and j["result"]["mode"] == "simulation" and j["result"]["simulated"]
    assert set(j["result"]["probabilities"]) == {"00", "11"} and sum(j["result"]["counts"].values()) == 200
    assert len(j["result"]["statevector"]) == 4
    j2 = authed_client.post(f"{B}/jobs", json={"circuit": BELL, "shots": 200, "seed": 5}).json()
    assert j2["result"]["counts"] == j["result"]["counts"]  # seeded reproducibility
    assert authed_client.get(f"{B}/jobs/{j['id']}").json()["id"] == j["id"]
    assert len(authed_client.get(f"{B}/jobs", params={"state": "succeeded"}).json()["items"]) == 2
    assert authed_client.get(f"{B}/jobs", params={"state": "failed"}).json()["items"] == []
    assert authed_client.delete(f"{B}/circuits/{cid}").status_code == 204
    assert authed_client.get(f"{B}/circuits/{cid}").status_code == 404
    assert authed_client.get(f"{B}/jobs/{j['id']}").json()["state"] == "succeeded"  # job outlives circuit


def test_job_validation(authed_client):
    assert authed_client.post(f"{B}/jobs", json={}).status_code == 422
    assert authed_client.post(f"{B}/jobs", json={"circuit": BELL, "circuit_id": str(uuid.uuid4())}).status_code == 422
    assert authed_client.post(f"{B}/jobs", json={"circuit": BELL, "backend": "nope"}).status_code == 422
    assert authed_client.post(f"{B}/jobs", json={"circuit_id": str(uuid.uuid4())}).status_code == 404
    assert authed_client.post(f"{B}/jobs", json={"circuit": BELL, "bogus": 1}).status_code == 422
    too_many = circ(1, [op("MEASURE", 0, cl=0)] * 11, ncl=1)
    j = authed_client.post(f"{B}/jobs", json={"circuit": too_many}).json()
    assert j["state"] == "failed" and "MEASURE" in j["error"] and j["result"] is None


def test_cancel(authed_client, session_factory, tenant_a):
    from aurora.quantum.models import QuantumJob

    j = authed_client.post(f"{B}/jobs", json={"circuit": BELL}).json()
    assert authed_client.post(f"{B}/jobs/{j['id']}/cancel").status_code == 409  # already finished
    with session_factory() as s:
        row = QuantumJob(tenant_id=tenant_a, circuit=BELL, state="queued", created_by=uuid.uuid4())
        s.add(row)
        s.commit()
        jid = str(row.id)
    r = authed_client.post(f"{B}/jobs/{jid}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled" and r.json()["finished_at"]


def test_rbac_and_tenant_isolation(authed_client, as_user, make_ctx, tenant_b):
    cid = authed_client.post(f"{B}/circuits", json={"name": "x", "circuit": BELL}).json()["id"]
    jid = authed_client.post(f"{B}/jobs", json={"circuit": BELL}).json()["id"]
    as_user(make_ctx(permissions={"quantum:read"}))
    assert authed_client.get(f"{B}/jobs").status_code == 200
    assert authed_client.post(f"{B}/jobs", json={"circuit": BELL}).status_code == 403
    assert authed_client.post(f"{B}/circuits", json={"name": "y", "circuit": BELL}).status_code == 403
    assert authed_client.post(f"{B}/jobs/{jid}/cancel").status_code == 403
    as_user(make_ctx(permissions={"quantum:read", "quantum:run"}))
    assert authed_client.delete(f"{B}/circuits/{cid}").status_code == 403
    as_user(make_ctx(permissions=set()))
    assert authed_client.get(f"{B}/capabilities").status_code == 403
    as_user(make_ctx(tenant_id=tenant_b))
    assert authed_client.get(f"{B}/circuits/{cid}").status_code == 404
    assert authed_client.get(f"{B}/jobs/{jid}").status_code == 404
    assert authed_client.post(f"{B}/jobs", json={"circuit_id": cid}).status_code == 404
    assert authed_client.post(f"{B}/jobs/{jid}/cancel").status_code == 404
    assert authed_client.delete(f"{B}/circuits/{cid}").status_code == 404
    assert authed_client.get(f"{B}/circuits").json()["items"] == []
    assert authed_client.get(f"{B}/jobs").json()["items"] == []


def test_audit_events(authed_client):
    authed_client.post(f"{B}/circuits", json={"name": "a", "circuit": BELL})
    authed_client.post(f"{B}/jobs", json={"circuit": BELL})
    r = authed_client.get("/api/v1/audit/events", params={"limit": 50})
    assert r.status_code == 200
    actions = {e["action"] for e in r.json()["items"]}
    assert {"quantum.circuit.create", "quantum.job.submit", "quantum.job.finish"} <= actions


def test_task_kind_registered_and_runs():
    from aurora.quantum.task_kinds import KINDS

    assert KINDS[0].kind == "quantum.run" and KINDS[0].required_permission == "quantum:run"
