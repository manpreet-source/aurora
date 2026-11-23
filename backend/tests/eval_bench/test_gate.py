from __future__ import annotations

import uuid

from aurora.contracts.eval_bench import SuiteScore
from aurora.eval_bench.compare import compare, gate

API = "/api/v1/eval"


def S(key: str, passed: int, failed: int, version: str = "1.0", errors: int = 0, total: int | None = None) -> SuiteScore:
    ex = passed + failed
    return SuiteScore(suite_key=key, category="math", total=total or ex + errors, executed=ex, passed=passed, failed=failed,
                      errors=errors, score=passed / ex if ex else None, version=version)


def test_gate_pure_pass_fail_inconclusive():
    base = [S("m", 8, 2)]
    g = lambda cand, **k: gate(base, cand, {}, {}, max_regression=0.02, require_same_versions=True,  # noqa: E731
                               sim_base=False, sim_cand=False, **k)
    assert g([S("m", 8, 2)]).verdict == "pass"
    assert g([S("m", 9, 1)]).passed is True
    bad = g([S("m", 7, 3)])
    assert bad.verdict == "fail" and not bad.passed and "dropped" in bad.reasons[0]
    assert g([S("m", 0, 0, errors=10)]).verdict == "inconclusive"
    assert g([]).verdict == "fail"  # missing suite can never pass the gate
    assert g([S("m", 8, 2, version="2.0")]).verdict == "fail"


def test_gate_tolerance_and_version_override():
    base = [S("m", 100, 0)]
    kw = dict(sim_base=False, sim_cand=False)
    assert gate(base, [S("m", 98, 2)], {}, {}, max_regression=0.02, require_same_versions=True, **kw).verdict == "pass"
    assert gate(base, [S("m", 97, 3)], {}, {}, max_regression=0.02, require_same_versions=True, **kw).verdict == "fail"
    out = gate(base, [S("m", 100, 0, version="2")], {}, {}, max_regression=0, require_same_versions=False, **kw)
    assert out.verdict == "pass" and any("allowed" in r for r in out.reasons)


def test_gate_simulated_mismatch_is_inconclusive():
    out = gate([S("m", 5, 0)], [S("m", 5, 0)], {}, {}, max_regression=0, require_same_versions=True,
               sim_base=True, sim_cand=False)
    assert out.verdict == "inconclusive"


def test_compare_pure_items_and_comparability():
    a, b = [S("m", 1, 1)], [S("m", 1, 1)]
    out = compare(uuid.uuid4(), uuid.uuid4(), a, b, {"m": {"i1": "passed", "i2": "failed"}},
                  {"m": {"i1": "failed", "i2": "passed"}}, seed_a=0, seed_b=0, sim_a=False, sim_b=False)
    d = out.deltas[0]
    assert out.comparable and d.delta == 0 and d.regressed_items == ["i1"] and d.improved_items == ["i2"]
    out = compare(uuid.uuid4(), uuid.uuid4(), a, [S("m", 1, 1, version="2")], {}, {}, seed_a=0, seed_b=1, sim_a=True, sim_b=False)
    assert not out.comparable and len(out.notes) == 3


def test_api_baseline_compare_gate_roundtrip(authed_client, stub_llm, answers, start_run):
    good = lambda msgs: answers[msgs[-1].content]  # noqa: E731
    stub_llm.handler = good
    base_run = start_run(["math-basic"], label="base")
    bl = authed_client.post(f"{API}/baselines", json={"run_id": base_run["id"], "label": "v1"})
    assert bl.status_code == 201 and bl.json()["scores"][0]["score"] == 1.0 and bl.json()["simulated"] is True
    assert [b["id"] for b in authed_client.get(f"{API}/baselines").json()] == [bl.json()["id"]]

    same = start_run(["math-basic"])
    g = authed_client.post(f"{API}/gate", json={"candidate_run_id": same["id"], "baseline_id": bl.json()["id"]}).json()
    assert g["verdict"] == "pass" and g["passed"] is True

    first_prompt = next(p for p in answers if "17 * 23" in p)
    stub_llm.handler = lambda msgs: "Answer: 0" if msgs[-1].content == first_prompt else good(msgs)
    worse = start_run(["math-basic"])
    assert worse["overall"] == 7 / 8
    g = authed_client.post(f"{API}/gate", json={"candidate_run_id": worse["id"], "baseline_id": bl.json()["id"]}).json()
    assert g["verdict"] == "fail" and g["deltas"][0]["regressed_items"] == ["math-basic-001"]
    g2 = authed_client.post(f"{API}/gate", json={"candidate_run_id": worse["id"], "baseline_id": bl.json()["id"],
                                                 "max_regression": 0.2}).json()
    assert g2["verdict"] == "pass"

    cmp = authed_client.post(f"{API}/compare", json={"run_a": base_run["id"], "run_b": worse["id"]}).json()
    assert cmp["comparable"] is True and cmp["deltas"][0]["delta"] == -0.125
    assert cmp["deltas"][0]["regressed_items"] == ["math-basic-001"]
    assert any("simulated" in n for n in cmp["notes"])


def test_baseline_requires_completed_run_with_executed_items(authed_client, stub_llm, start_run):
    stub_llm.fail_with = RuntimeError("down")
    run = start_run(["math-basic"], limit_items=2)
    r = authed_client.post(f"{API}/baselines", json={"run_id": run["id"], "label": "empty"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "nothing_executed"
    assert authed_client.post(f"{API}/gate", json={"candidate_run_id": run["id"], "baseline_id": str(uuid.uuid4())}).status_code == 404
