from __future__ import annotations

from aurora.eval_bench.checkers import check_item, extract_code, final_answer


def _chk(kind: str, expected, out: str, **spec) -> str:
    return check_item({"checker": {"kind": kind, **spec}, "expected": expected}, out).verdict


def test_exact_uses_final_answer_line_and_normalisation():
    assert _chk("exact", "Ria", "Reasoning...\nAnswer: ria.") == "passed"
    assert _chk("exact", "Ria", "Answer: Tom") == "failed"
    assert _chk("exact", "x", "y", accept=["y"]) == "passed"
    assert final_answer("no marker here ") == "no marker here"


def test_numeric_tolerance_and_commas():
    assert _chk("numeric", 5050, "Answer: 5,050") == "passed"
    assert _chk("numeric", 0.875, "about 0.875") == "passed"
    assert _chk("numeric", 10, "Answer: 10.4", abs_tol=0.5) == "passed"
    assert _chk("numeric", 10, "Answer: 11") == "failed"
    assert _chk("numeric", 10, "no digits") == "failed"
    assert _chk("numeric", "abc", "10") == "error"


def test_regex_contains_set_match():
    assert _chk("regex", None, "The code is AB-12", pattern=r"[A-Z]{2}-\d+") == "passed"
    assert _chk("regex", None, "x", pattern="(") == "error"
    assert _chk("contains", ["alpha", "beta"], "BETA then Alpha") == "passed"
    assert _chk("contains", ["alpha", "beta"], "alpha only") == "failed"
    assert _chk("contains", ["alpha", "beta"], "alpha only", mode="any") == "passed"
    assert _chk("set_match", ["a", "b"], "Answer: b, a") == "passed"
    assert _chk("set_match", ["a", "b"], 'Answer: ["a"]') == "failed"


def test_tool_trace():
    exp = [{"tool": "read_file", "args": {"path": "x"}}, {"tool": "calculator", "args": {}}]
    ok = '```json\n[{"tool":"read_file","args":{"path":"x"}},{"tool":"calculator","args":{"expression":"1"}}]\n```'
    assert _chk("tool_trace", exp, ok) == "passed"
    assert _chk("tool_trace", exp, '[{"tool":"calculator","args":{}}]') == "failed"
    assert _chk("tool_trace", exp, '[{"tool":"read_file","args":{"path":"y"}},{"tool":"calculator"}]') == "failed"
    assert _chk("tool_trace", exp, "I will read the file") == "failed"


def test_unsupported_checker_is_error_not_fail():
    assert _chk("unit_tests", None, "code") == "error"
    assert extract_code("text\n```python\nx = 1\n```\n") == "x = 1"
