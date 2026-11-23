"""Tests for datasets/evaluation/*.jsonl and scripts/validate_datasets.py (checker semantics + recomputation)."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
DATASETS = ROOT / "datasets"
_spec = importlib.util.spec_from_file_location("validate_datasets", ROOT / "scripts" / "validate_datasets.py")
assert _spec and _spec.loader
V = importlib.util.module_from_spec(_spec)
sys.modules["validate_datasets"] = V
_spec.loader.exec_module(V)

SUITES = sorted((DATASETS / "evaluation").glob("*.jsonl"))


def items(path: Path) -> list[dict[str, Any]]:
    return V.load_jsonl(path)


def test_at_least_eight_suites_and_categories() -> None:
    assert len(SUITES) >= 8
    cats = {items(p)[0]["category"] for p in SUITES}
    assert {"math", "reasoning", "coding", "retrieval", "tool_use", "error_recovery", "long_horizon"} <= cats


def test_enums_match_contract() -> None:
    from aurora.contracts.eval_bench import CheckerKind, SuiteCategory

    assert {c.value for c in CheckerKind} == V.CHECKERS
    assert {c.value for c in SuiteCategory} == V.CATEGORIES


@pytest.mark.parametrize("path", SUITES, ids=lambda p: p.stem)
def test_suite_structure(path: Path) -> None:
    rows = items(path)
    assert len(rows) >= 8
    for row in rows:
        assert V.structural_errors(row, path.stem) == []
        assert row["licence"] == "CC0-1.0"
    assert len({r["id"] for r in rows}) == len(rows)


def test_full_validation_passes_including_code() -> None:
    report = V.validate_all(DATASETS, run_code=True)
    assert report["errors"] == []
    assert report["total_items"] >= 150
    assert report["suites"]["coding_python"]["failing_items"] == 0


def test_ids_unique_across_suites() -> None:
    ids = [r["id"] for p in SUITES for r in items(p)]
    assert len(ids) == len(set(ids))


def test_corpus_licence_and_provenance() -> None:
    docs = items(DATASETS / "corpora" / "port_halden.jsonl")
    assert len(docs) >= 10
    assert all(d["licence"] == "CC0-1.0" and d["provenance"] for d in docs)


def test_readme_documents_every_suite() -> None:
    readme = (DATASETS / "README.md").read_text(encoding="utf-8")
    assert "CC0-1.0" in readme
    for p in SUITES:
        assert f"`{p.stem}`" in readme


def test_retrieval_includes_unanswerable_items() -> None:
    rows = items(DATASETS / "evaluation" / "retrieval_qa.jsonl")
    assert any(not r["metadata"]["answerable"] for r in rows)
    assert any(r["metadata"]["answerable"] for r in rows)


# ----- tamper detection: the validator must catch a wrong expected answer
def test_validator_detects_tampered_answers(tmp_path: Path) -> None:
    (tmp_path / "evaluation").mkdir()
    (tmp_path / "corpora").mkdir()
    for p in SUITES:
        if p.stem != "math_arithmetic":
            continue
        rows = items(p)
        rows[0]["expected"] = rows[0]["expected"] + 1
        (tmp_path / "evaluation" / p.name).write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    report = V.validate_all(tmp_path, run_code=False)
    assert any("math_arithmetic-001" in e and "arith" in e for e in report["errors"])


def test_validator_detects_weak_code_tests(tmp_path: Path) -> None:
    (tmp_path / "evaluation").mkdir()
    row = items(DATASETS / "evaluation" / "coding_python.jsonl")[0]
    row["checker"]["tests"] = f"from solution import {row['checker']['entrypoint']}\nprint('ok')\n"
    (tmp_path / "evaluation" / "coding_python.jsonl").write_text(json.dumps(row), encoding="utf-8")
    report = V.validate_all(tmp_path, run_code=True)
    assert any("PASSES the tests" in e or "stub passes" in e for e in report["errors"])


def test_validator_detects_bad_licence_and_suite(tmp_path: Path) -> None:
    (tmp_path / "evaluation").mkdir()
    row = items(DATASETS / "evaluation" / "math_arithmetic.jsonl")[0]
    row["licence"] = "MIT"
    (tmp_path / "evaluation" / "math_arithmetic.jsonl").write_text(json.dumps(row), encoding="utf-8")
    assert any("licence" in e for e in V.validate_all(tmp_path, run_code=False)["errors"])


# ----- checker semantics
def test_exact_checker() -> None:
    c = {"kind": "exact"}
    assert V.check_answer(c, "Paris", "  paris ")
    assert not V.check_answer(c, "Paris", "Paris, France")
    assert not V.check_answer({"kind": "exact", "case_sensitive": True}, "Paris", "paris")
    assert V.check_answer({"kind": "exact", "normalize": "json"}, '{"a": 1}', '{ "a":1 }')
    assert not V.check_answer({"kind": "exact", "normalize": "json"}, '{"a": 1}', "{'a': 1}")
    assert not V.check_answer(c, "x", None)


def test_numeric_checker() -> None:
    assert V.check_answer({"kind": "numeric", "abs_tol": 0}, 1204.5, "1,204.50")
    assert V.check_answer({"kind": "numeric", "abs_tol": 0}, 5, "5.")
    assert not V.check_answer({"kind": "numeric", "abs_tol": 0}, 5, "five")
    assert not V.check_answer({"kind": "numeric", "abs_tol": 0}, 5, "5.01")
    assert V.check_answer({"kind": "numeric", "abs_tol": 0.1}, 5, "5.05")
    assert V.check_answer({"kind": "numeric", "rel_tol": 0.01}, 100, "100.9")
    assert not V.check_answer({"kind": "numeric"}, 1, True)


def test_regex_and_contains_checkers() -> None:
    assert V.check_answer({"kind": "regex", "pattern": r"(?<![\d.,])31(?![\d])"}, "31", "It is 31 metres")
    assert not V.check_answer({"kind": "regex", "pattern": r"(?<![\d.,])31(?![\d])"}, "31", "It is 310 metres")
    assert V.check_answer({"kind": "regex", "pattern": "^hello$", "flags": "i"}, "", "HELLO")
    assert V.check_answer({"kind": "contains", "values": ["Ilse Varga"]}, "", "donated by ilse  varga")
    assert not V.check_answer({"kind": "contains", "values": ["a", "b"]}, "", "a only")
    assert V.check_answer({"kind": "contains", "values": ["a", "b"], "mode": "any"}, "", "a only")


def test_set_match_checker() -> None:
    c = {"kind": "set_match", "ordered": False}
    assert V.check_answer(c, [2, 3, 5], "5, 3, 2")
    assert V.check_answer(c, [2, 3, 5], "[2, 3, 5]")
    assert not V.check_answer(c, [2, 3, 5], "2, 3")
    assert not V.check_answer(c, [2, 3], "2, 3, 3")
    assert not V.check_answer({"kind": "set_match", "ordered": True}, [2, 3], "3, 2")
    assert V.check_answer({"kind": "set_match", "ordered": True}, [1, 2], [1.0, 2.0])


TOOLS = {"calc": {"required": ["expression"]}, "read": {"required": ["path"]}}


def test_tool_trace_checker() -> None:
    chk = {"kind": "tool_trace", "tools": TOOLS, "ordered": True}
    exp = [{"tool": "read", "args": {"path": "/a"}}, {"tool": "calc", "args": {"expression": "1+1"}}]
    assert V.check_answer(chk, exp, json.dumps(exp))
    assert not V.check_answer(chk, exp, json.dumps(exp[::-1]))
    assert V.check_answer({**chk, "ordered": False}, exp, json.dumps(exp[::-1]))
    assert not V.check_answer(chk, exp, json.dumps(exp[:1]))
    assert not V.check_answer(chk, exp, "not json")
    # unknown tools are denied even if expected lists them
    bad = [{"tool": "drop_database", "args": {}}]
    assert not V.check_answer(chk, bad, json.dumps(bad))
    # missing required arg
    assert not V.check_answer(chk, [{"tool": "read", "args": {}}], json.dumps([{"tool": "read", "args": {}}]))
    # empty trace is correct when no call is expected
    assert V.check_answer(chk, [], "[]")
    assert not V.check_answer(chk, [], json.dumps(exp[:1]))


def test_tool_trace_args_regex() -> None:
    chk = {"kind": "tool_trace", "tools": TOOLS, "ordered": True, "args_regex": {"0.expression": r"\s*2\s*\*\s*3\s*"}}
    exp = [{"tool": "calc", "args": {"expression": "2*3"}}]
    assert V.check_answer(chk, exp, json.dumps([{"tool": "calc", "args": {"expression": " 2 * 3"}}]))
    assert not V.check_answer(chk, exp, json.dumps([{"tool": "calc", "args": {"expression": "2*4"}}]))


def test_unit_tests_kind_not_handled_by_check_answer() -> None:
    with pytest.raises(ValueError, match="unit_tests"):
        V.check_answer({"kind": "unit_tests"}, "x", "y")


# ----- safe evaluators
def test_safe_arith_rejects_code() -> None:
    assert V.safe_arith("2 + 3 * 4") == 14
    for bad in ("__import__('os')", "2 ** 999", "[1]", "abs(1)"):
        with pytest.raises(ValueError, match="disallowed|too large"):
            V.safe_arith(bad)


def test_safe_bool_rejects_code() -> None:
    assert V.safe_bool("(not a) or b", {"a": False, "b": False})
    with pytest.raises(TypeError):
        V.safe_bool("__import__('os')", {})


def test_order_solver_unique_and_detects_ambiguity() -> None:
    names = ["A", "B", "C", "D"]
    cons = [["gt", "A", "B"], ["gt", "B", "C"], ["gt", "C", "D"]]
    assert V.order_solutions(names, cons) == [["A", "B", "C", "D"]]
    assert len(V.order_solutions(names, cons[:2])) > 1


def test_simulators() -> None:
    assert V.run_counter(5, [["add", 3], ["mul", 4], ["floordiv", 5]]) == 6
    assert V.run_grid([0, 0], "NNE", [[0, 2]]) == "1,1"
    assert V.run_seq_op({"op": "primes_below", "n": 12}) == [2, 3, 5, 7, 11]


def test_expected_answers_pass_and_wrong_fail_per_suite() -> None:
    for p in SUITES:
        for row in items(p):
            if row["checker"]["kind"] == "unit_tests":
                continue
            assert V.check_answer(row["checker"], row["expected"], row["expected"]), row["id"]
            assert not V.check_answer(row["checker"], row["expected"], V.wrong_answer(row)), row["id"]


def test_prompts_do_not_leak_answers_for_computed_math() -> None:
    for row in items(DATASETS / "evaluation" / "math_arithmetic.jsonl"):
        assert not re.search(rf"=\s*{re.escape(str(row['expected']))}\b", row["prompt"])
