"""Cross-check cases that touch qiskit-aer. NOT collected by the normal run (the file name does not match test_*.py):
`test_quantum_flow.py` launches this file in a child process, because qiskit 2.6.2 / qiskit-aer 0.18.4 on this machine
(macOS arm64, CPython 3.12) segfaults the whole interpreter when circuits are built in a third *new* thread (reproduced
outside Aurora with a 10-line script: 3 sequential `threading.Thread`s each building and running an Aer circuit).
A segfault here would otherwise kill the shared pytest process."""

from __future__ import annotations

import math
from typing import Any

import pytest
from fastapi.testclient import TestClient

from .helpers import API, ok
from .test_quantum_flow import BELL, GHZ3, ROT


def job_probs(c: TestClient, circuit: dict[str, Any]) -> dict[str, float]:
    return ok(c.post(f"{API}/quantum/jobs", json={"circuit": circuit, "shots": 0}))["result"]["probabilities"]


def check(c: TestClient, circuit: dict[str, Any], tol: float = 0.03) -> None:
    cc = ok(c.post(f"{API}/quantum/providers/crosscheck", json={"circuit": circuit, "shots": 20000, "seed": 5, "tolerance": tol}))
    assert cc["qiskit_available"] is True and cc["agree"] is True and cc["max_abs_diff"] < tol
    own = job_probs(c, circuit)  # numpy simulator vs qiskit-aer vs analytic: three independent sources
    assert cc["numpy_probabilities"] == pytest.approx(own)
    assert set(cc["qiskit_probabilities"]) == set(own)  # same bit-ordering convention (qubit 0 rightmost)
    for k, v in own.items():
        assert cc["qiskit_probabilities"][k] == pytest.approx(v, abs=tol)


def test_single_client_suite(authed_client: TestClient) -> None:
    """All cases through ONE client, i.e. one request worker thread (the supported, stable usage)."""
    c = authed_client
    for circuit in (BELL, GHZ3, ROT):
        check(c, circuit)
    own = job_probs(c, ROT)
    p1 = math.sin(1.1 / 2) ** 2  # analytic: RY(1.1)|0> on qubit 0, |-> on qubit 1
    assert own == pytest.approx({"00": (1 - p1) / 2, "01": p1 / 2, "10": (1 - p1) / 2, "11": p1 / 2})
    # the check is a statistical test, not a rubber stamp: 50 shots vs a 1e-4 tolerance must report disagreement
    bad = ok(c.post(f"{API}/quantum/providers/crosscheck", json={"circuit": ROT, "shots": 50, "seed": 1, "tolerance": 0.0001}))
    assert bad["qiskit_available"] is True and bad["agree"] is False and bad["max_abs_diff"] > 0.0001


@pytest.mark.parametrize("circuit", [BELL, GHZ3, ROT, BELL], ids=["a", "b", "c", "d"])
def test_fresh_client_per_case(authed_client: TestClient, circuit: dict[str, Any]) -> None:
    """Each case gets a brand-new app/client (new request threads): this is what crashes the interpreter here."""
    check(authed_client, circuit)
