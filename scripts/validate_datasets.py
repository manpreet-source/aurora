"""Validate AURORA evaluation datasets (datasets/evaluation/*.jsonl) by recomputation.

Every item is checked structurally (contracts/eval_bench.py item format) and semantically: the stored expected
answer is re-derived programmatically from the item's ``metadata.verify`` spec (arithmetic re-evaluated, puzzles
brute-forced, simulations replayed, retrieval answers located in the included corpus, code tasks executed against
a reference solution AND a deliberately wrong solution). The checkers implemented here are also the reference
semantics for the ``eval_bench`` runner (``check_answer``).

Code execution note: ``unit_tests`` items run only the dataset author's own reference/wrong solutions in a local
subprocess (``python -E -s``, timeout) while *validating the dataset*. Model-generated code must never be run here;
the eval runner executes it only through the sandbox module.

Usage: python scripts/validate_datasets.py [--datasets-dir DIR] [--no-code] [--json]
"""

from __future__ import annotations

import argparse
import ast
import itertools
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = {"reasoning", "math", "coding", "retrieval", "tool_use", "long_horizon", "error_recovery"}
CHECKERS = {"exact", "numeric", "regex", "contains", "unit_tests", "set_match", "tool_trace"}
LICENCE = "CC0-1.0"
REQUIRED = ("id", "suite", "version", "category", "prompt", "checker", "expected", "licence", "metadata")


# ----------------------------------------------------------------------------- checkers (reference semantics)
def _norm_text(value: Any, case_sensitive: bool = False) -> str:
    text = " ".join(str(value).split())
    return text if case_sensitive else text.casefold()


def _parse_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().rstrip(".").replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _parse_list(actual: Any) -> list[Any] | None:
    if isinstance(actual, list):
        return actual
    text = str(actual).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return parsed
    except ValueError:
        pass
    if not text:
        return []
    return [p.strip() for p in text.strip("[]").split(",")]


def _norm_elem(value: Any) -> Any:
    number = _parse_number(value)
    if number is not None:
        return number
    return _norm_text(value)


def _args_equal(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_args_equal(a[k], b[k]) for k in a)
    na, nb = _parse_number(a), _parse_number(b)
    if na is not None and nb is not None and not isinstance(a, str | bool) and not isinstance(b, str | bool):
        return math.isclose(na, nb, abs_tol=1e-9)
    return a == b


def _check_trace(checker: dict[str, Any], expected: Any, actual: Any) -> bool:
    calls = actual
    if isinstance(actual, str):
        try:
            calls = json.loads(actual)
        except ValueError:
            return False
    if not isinstance(calls, list) or not all(isinstance(c, dict) for c in calls):
        return False
    tools: dict[str, Any] = checker.get("tools", {})
    for call in calls:
        name = call.get("tool")
        args = call.get("args", {})
        if name not in tools or not isinstance(args, dict):  # unknown tools are always a failure
            return False
        if not set(tools[name].get("required", [])) <= set(args):
            return False
    if len(calls) != len(expected):
        return False
    regexes: dict[str, str] = checker.get("args_regex", {})

    def match(exp: dict[str, Any], got: dict[str, Any], index: int) -> bool:
        if exp["tool"] != got["tool"]:
            return False
        exp_args, got_args = exp.get("args", {}), got.get("args", {})
        if exp_args.keys() != got_args.keys():
            return False
        for key, value in exp_args.items():
            pattern = regexes.get(f"{index}.{key}")
            if pattern is not None:
                if not re.fullmatch(pattern, str(got_args[key])):
                    return False
            elif not _args_equal(value, got_args[key]):
                return False
        return True

    if checker.get("ordered", True):
        return all(match(e, g, i) for i, (e, g) in enumerate(zip(expected, calls, strict=True)))
    remaining = list(range(len(calls)))
    for i, exp in enumerate(expected):
        hit = next((j for j in remaining if match(exp, calls[j], i)), None)
        if hit is None:
            return False
        remaining.remove(hit)
    return True


def check_answer(checker: dict[str, Any], expected: Any, actual: Any) -> bool:
    """Deterministic pass/fail for one non-code item. ``unit_tests`` items are executed via the sandbox, not here."""
    kind = checker["kind"]
    if actual is None:
        return False
    if kind == "exact":
        if checker.get("normalize") == "json":
            try:
                return bool(json.loads(str(actual)) == json.loads(str(expected)))
            except ValueError:
                return False
        cs = bool(checker.get("case_sensitive", False))
        return _norm_text(actual, cs) == _norm_text(expected, cs)
    if kind == "numeric":
        got, want = _parse_number(actual), _parse_number(expected)
        if got is None or want is None:
            return False
        return math.isclose(got, want, rel_tol=float(checker.get("rel_tol", 0.0)),
                            abs_tol=max(float(checker.get("abs_tol", 0.0)), 1e-9))
    if kind == "regex":
        flags = sum({"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}[f] for f in checker.get("flags", ""))
        return re.search(checker["pattern"], str(actual), flags) is not None
    if kind == "contains":
        cs = bool(checker.get("case_sensitive", False))
        hay = _norm_text(actual, cs)
        hits = [_norm_text(v, cs) in hay for v in checker["values"]]
        return all(hits) if checker.get("mode", "all") == "all" else any(hits)
    if kind == "set_match":
        got_list, want_list = _parse_list(actual), _parse_list(expected)
        if got_list is None or want_list is None:
            return False
        got_n, want_n = [_norm_elem(v) for v in got_list], [_norm_elem(v) for v in want_list]
        if checker.get("ordered", False):
            return got_n == want_n
        return len(got_n) == len(want_n) and sorted(map(repr, got_n)) == sorted(map(repr, want_n))
    if kind == "tool_trace":
        return _check_trace(checker, expected, actual)
    raise ValueError(f"check_answer does not handle checker kind {kind!r}")


# ----------------------------------------------------------------------------- safe expression evaluation
def safe_arith(expr: str) -> int | float:
    def ev(node: ast.AST) -> int | float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if isinstance(node, ast.BinOp):
            a, b = ev(node.left), ev(node.right)
            ops: dict[type, Any] = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b,
                                    ast.Div: lambda: a / b, ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b}
            if isinstance(node.op, ast.Pow):
                if abs(b) > 12 or abs(a) > 10_000:
                    raise ValueError("power too large")
                return a**b
            if type(node.op) in ops:
                return ops[type(node.op)]()  # type: ignore[no-any-return]
        raise ValueError(f"disallowed expression: {expr!r}")

    return ev(ast.parse(expr, mode="eval"))


def safe_bool(expr: str, env: dict[str, bool]) -> bool:
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expression | ast.BoolOp | ast.UnaryOp | ast.Not | ast.Name | ast.Load
                          | ast.And | ast.Or | ast.Constant):
            raise TypeError(f"disallowed boolean expression: {expr!r}")
    return bool(eval(compile(tree, "<bool>", "eval"), {"__builtins__": {}}, dict(env)))  # nosec B307 - AST whitelisted to bool ops/names/constants above  # noqa: S307


# ----------------------------------------------------------------------------- prompt renderers (shared with the generator)
def render_quadratic(s: int, p: int) -> str:
    return f"x^2 {'-' if s >= 0 else '+'} {abs(s)}x {'+' if p >= 0 else '-'} {abs(p)} = 0"


def render_order_constraint(c: list[str]) -> str:
    kind = c[0]
    if kind == "gt":
        return f"{c[1]} is taller than {c[2]}."
    if kind == "not_first":
        return f"{c[1]} is not the tallest."
    if kind == "not_last":
        return f"{c[1]} is not the shortest."
    if kind == "next":
        return f"{c[1]} is immediately taller than {c[2]} (no one is between them)."
    raise ValueError(kind)


def render_order_prompt(names: list[str], constraints: list[list[str]]) -> str:
    lines = [f"Four people ({', '.join(names)}) have different heights. Facts:"]
    lines += [f"- {render_order_constraint(c)}" for c in constraints]
    lines.append("List all four from tallest to shortest, comma-separated, with no other text.")
    return "\n".join(lines)


def order_solutions(names: list[str], constraints: list[list[str]]) -> list[list[str]]:
    sols: list[list[str]] = []
    for perm in itertools.permutations(names):  # perm[0] is tallest
        pos = {n: i for i, n in enumerate(perm)}
        ok = True
        for c in constraints:
            if c[0] == "gt":
                ok = pos[c[1]] < pos[c[2]]
            elif c[0] == "not_first":
                ok = pos[c[1]] != 0
            elif c[0] == "not_last":
                ok = pos[c[1]] != len(perm) - 1
            elif c[0] == "next":
                ok = pos[c[1]] + 1 == pos[c[2]]
            if not ok:
                break
        if ok:
            sols.append(list(perm))
    return sols


def render_counter_prompt(start: int, ops: list[list[Any]]) -> str:
    verbs = {"add": "add {n}", "sub": "subtract {n}", "mul": "multiply by {n}", "floordiv": "integer-divide (round down) by {n}"}
    lines = [f"A register starts at {start}. Apply these steps in order:"]
    lines += [f"{i}. {verbs[op].format(n=n)}" for i, (op, n) in enumerate(ops, 1)]
    lines.append("What is the final value of the register? Reply with only the number.")
    return "\n".join(lines)


def run_counter(start: int, ops: list[list[Any]]) -> int:
    value = start
    for op, n in ops:
        value = {"add": value + n, "sub": value - n, "mul": value * n, "floordiv": value // n if n else value}[op]
    return value


def render_grid_prompt(start: list[int], moves: str, blocked: list[list[int]]) -> str:
    return (f"A robot starts at (x={start[0]}, y={start[1]}) on an unbounded grid. N increases y by 1, S decreases y by 1, "
            f"E increases x by 1, W decreases x by 1. Cells {', '.join(f'({x},{y})' for x, y in blocked) or 'none'} are "
            f"blocked: a move into a blocked cell is skipped and the robot stays where it is. Moves in order: {moves}. "
            "Reply with the final position as x,y (for example 3,-1) and nothing else.")


def run_grid(start: list[int], moves: str, blocked: list[list[int]]) -> str:
    x, y = start
    wall = {(a, b) for a, b in blocked}
    delta = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}
    for m in moves:
        dx, dy = delta[m]
        if (x + dx, y + dy) not in wall:
            x, y = x + dx, y + dy
    return f"{x},{y}"


def render_corpus_prompt(question: str, docs: list[dict[str, Any]]) -> str:
    passages = "\n".join(f"[{d['id']}] {d['text']}" for d in docs)
    return (f"Answer using ONLY the passages below. If they do not contain the answer, say that it is not stated.\n\n"
            f"{passages}\n\nQuestion: {question}\nAnswer briefly.")


def is_prime(n: int) -> bool:
    return n >= 2 and all(n % d for d in range(2, int(n**0.5) + 1))


def run_seq_op(spec: dict[str, Any]) -> Any:
    op = spec["op"]
    if op == "primes_below":
        return [n for n in range(2, spec["n"]) if is_prime(n)]
    if op == "common":
        return sorted(set(spec["a"]) & set(spec["b"]))
    if op == "sorted_desc":
        return sorted(spec["values"], reverse=True)
    if op == "distinct_count":
        return len(set(spec["values"]))
    if op == "anagrams_of":
        return sorted(w for w in spec["words"] if sorted(w) == sorted(spec["target"]) and w != spec["target"])
    raise ValueError(op)


def render_seq_prompt(spec: dict[str, Any]) -> str:
    op = spec["op"]
    if op == "primes_below":
        return f"List every prime number smaller than {spec['n']}, in ascending order, comma-separated."
    if op == "common":
        return f"List the numbers that appear in both lists, ascending, comma-separated. A = {spec['a']}; B = {spec['b']}."
    if op == "sorted_desc":
        return f"Sort these numbers from largest to smallest, comma-separated: {spec['values']}."
    if op == "distinct_count":
        return f"How many distinct values are in this list? {spec['values']} Reply with only the number."
    if op == "anagrams_of":
        return (f"From the word list {spec['words']}, list the words that are anagrams of '{spec['target']}' "
                "(excluding the word itself), alphabetically, comma-separated.")
    raise ValueError(op)


# ----------------------------------------------------------------------------- per-item semantic verification
def _get_corpus(root: Path, rel: str, cache: dict[str, dict[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    if rel not in cache:
        docs = [json.loads(line) for line in (root / rel).read_text(encoding="utf-8").splitlines() if line.strip()]
        cache[rel] = {d["id"]: d for d in docs}
    return cache[rel]


def verify_item(item: dict[str, Any], root: Path, corpus_cache: dict[str, dict[str, dict[str, Any]]]) -> list[str]:
    """Re-derive the expected answer from metadata.verify; return error strings (empty = verified)."""
    errs: list[str] = []
    spec = item["metadata"].get("verify")
    if not isinstance(spec, dict) or "type" not in spec:
        return ["metadata.verify missing"]
    vt, exp, prompt = spec["type"], item["expected"], item["prompt"]
    try:
        if vt == "arith":
            value = safe_arith(spec["expression"])
            if not math.isclose(float(value), float(exp), abs_tol=1e-9):
                errs.append(f"arith: {spec['expression']} = {value}, expected {exp}")
            if spec["expression"] not in prompt:
                errs.append("arith: expression not in prompt")
            if "/" in spec["expression"] and "//" not in spec["expression"] and float(value) != int(value):
                errs.append("arith: non-integer division")
        elif vt == "linear":
            a, b, c = spec["a"], spec["b"], spec["c"]
            if a * exp + b != c:
                errs.append(f"linear: {a}*{exp}+{b} != {c}")
            if f"{a}x + {b} = {c}" not in prompt:
                errs.append("linear: prompt does not state the equation")
        elif vt == "quadratic":
            s, p = spec["sum"], spec["prod"]
            roots = _parse_list(exp) or []
            if len(set(roots)) != 2 or any(r * r - s * r + p != 0 for r in roots):
                errs.append("quadratic: roots do not satisfy the equation")
            if render_quadratic(s, p) not in prompt:
                errs.append("quadratic: prompt does not state the equation")
        elif vt == "order":
            names, cons = spec["names"], spec["constraints"]
            sols = order_solutions(names, cons)
            if len(sols) != 1:
                errs.append(f"order: {len(sols)} solutions (need exactly 1)")
            elif ", ".join(sols[0]) != exp:
                errs.append(f"order: solution {sols[0]} != expected {exp}")
            if prompt != render_order_prompt(names, cons):
                errs.append("order: prompt does not match constraints")
        elif vt == "entailment":
            names = spec["vars"]
            premises, conclusion = spec["premises"], spec["conclusion"]
            models = [dict(zip(names, vals, strict=True)) for vals in itertools.product([False, True], repeat=len(names))]
            sat = [m for m in models if all(safe_bool(p, m) for p in premises)]
            if not sat:
                errs.append("entailment: premises unsatisfiable")
            entailed = all(safe_bool(conclusion, m) for m in sat)
            refuted = all(not safe_bool(conclusion, m) for m in sat)
            truth = "yes" if entailed else ("no" if refuted else "undetermined")
            if truth != exp:
                errs.append(f"entailment: truth-table says {truth}, expected {exp}")
        elif vt == "sequence":
            truth = run_seq_op(spec["spec"])
            if not check_answer(item["checker"], exp, truth if isinstance(truth, list) else str(truth)):
                errs.append(f"sequence: recomputed {truth} != expected {exp}")
            if prompt != render_seq_prompt(spec["spec"]):
                errs.append("sequence: prompt does not match spec")
        elif vt == "counter":
            if run_counter(spec["start"], spec["ops"]) != exp:
                errs.append(f"counter: replay gives {run_counter(spec['start'], spec['ops'])}, expected {exp}")
            if prompt != render_counter_prompt(spec["start"], spec["ops"]):
                errs.append("counter: prompt does not match ops")
        elif vt == "grid":
            if run_grid(spec["start"], spec["moves"], spec["blocked"]) != exp:
                errs.append("grid: replay mismatch")
            if prompt != render_grid_prompt(spec["start"], spec["moves"], spec["blocked"]):
                errs.append("grid: prompt does not match spec")
        elif vt == "corpus":
            docs_by_id = _get_corpus(root, spec["corpus"], corpus_cache)
            docs = [docs_by_id[i] for i in spec["doc_ids"]]
            if prompt != render_corpus_prompt(spec["question"], docs):
                errs.append("corpus: prompt does not match question + passages")
            gold = docs_by_id[spec["gold"]] if spec.get("gold") else None
            if gold is not None:
                if spec["gold"] not in spec["doc_ids"]:
                    errs.append("corpus: gold doc not among included passages")
                if str(exp).casefold() not in gold["text"].casefold():
                    errs.append("corpus: expected answer text not in gold passage")
                if not check_answer(item["checker"], exp, exp):
                    errs.append("corpus: checker rejects the gold answer text")
                if not check_answer(item["checker"], exp, gold["text"]):
                    errs.append("corpus: checker rejects gold passage")
            else:  # unanswerable by design
                text = " ".join(d["text"] for d in docs).casefold()
                for term in spec["absent_terms"]:
                    if term.casefold() in text:
                        errs.append(f"corpus: unanswerable item but passages mention {term!r}")
        elif vt == "backoff":
            delays = []
            for i in range(spec["retries"]):
                delays.append(min(spec["base"] * spec["factor"] ** i, spec["cap"]))
            if delays != exp:
                errs.append(f"backoff: {delays} != {exp}")
        elif vt == "retryable":
            truth = [c for c in spec["codes"] if c in (408, 429) or 500 <= c <= 599]
            if sorted(truth) != sorted(exp):
                errs.append(f"retryable: {truth} != {exp}")
        elif vt == "circuit":
            fails, opened = 0, None
            for i, outcome in enumerate(spec["sequence"], 1):
                fails = fails + 1 if outcome == "F" else 0
                if fails >= spec["threshold"]:
                    opened = i
                    break
            if opened != exp:
                errs.append(f"circuit: opens at {opened}, expected {exp}")
        elif vt == "saga":
            truth = list(range(spec["failed_step"] - 1, 0, -1))
            if truth != exp:
                errs.append(f"saga: {truth} != {exp}")
        elif vt == "json_repair":
            if ast.literal_eval(spec["broken"]) != json.loads(exp):
                errs.append("json_repair: expected does not equal the parsed broken literal")
            if spec["broken"] not in prompt:
                errs.append("json_repair: broken text not in prompt")
        elif vt == "tool_trace":
            tools = item["checker"].get("tools", {})
            for call in exp:
                if call["tool"] not in tools or not set(tools[call["tool"]].get("required", [])) <= set(call["args"]):
                    errs.append(f"tool_trace: expected call {call} is not valid for the declared tools")
            for name in tools:
                if f"`{name}`" not in prompt:
                    errs.append(f"tool_trace: tool {name} not described in prompt")
            for key, pattern in item["checker"].get("args_regex", {}).items():
                idx, arg = key.split(".", 1)
                if not re.fullmatch(pattern, str(exp[int(idx)]["args"][arg])):
                    errs.append(f"tool_trace: args_regex {key} does not match the expected call")
        elif vt == "reviewed":
            if not spec.get("rationale"):
                errs.append("reviewed: rationale required")
        elif vt == "code":
            pass  # executed in run_code_checks
        else:
            errs.append(f"unknown verify type {vt!r}")
    except Exception as exc:  # noqa: BLE001 - report any verification failure as a dataset error
        errs.append(f"{vt}: verification raised {type(exc).__name__}: {exc}")
    return errs


# ----------------------------------------------------------------------------- code items
def run_python_tests(solution: str, tests: str, timeout: float = 10.0) -> tuple[bool, str]:
    """Run author-written solution+tests in an isolated-mode subprocess. Dataset validation only."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "solution.py").write_text(solution, encoding="utf-8")
        (Path(tmp) / "run_tests.py").write_text(tests, encoding="utf-8")
        try:
            proc = subprocess.run([sys.executable, "-E", "-s", "run_tests.py"], cwd=tmp, capture_output=True, text=True,
                                  timeout=timeout, check=False, env={})
        except subprocess.TimeoutExpired:
            return False, "timeout"
        return proc.returncode == 0, (proc.stdout + proc.stderr)[-400:]


def run_code_checks(item: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    meta, chk = item["metadata"], item["checker"]
    for key in ("reference_solution", "wrong_solution"):
        if not isinstance(meta.get(key), str):
            return [f"metadata.{key} missing"]
    if chk.get("language") != "python" or not chk.get("entrypoint") or not chk.get("tests"):
        return ["unit_tests checker needs language=python, entrypoint, tests"]
    if f"def {chk['entrypoint']}(" not in meta["reference_solution"]:
        errs.append("reference solution does not define the entrypoint")
    if chk["entrypoint"] not in item["prompt"]:
        errs.append("prompt does not name the entrypoint")
    ok, out = run_python_tests(meta["reference_solution"], chk["tests"])
    if not ok:
        errs.append(f"reference solution FAILS its tests: {out}")
    bad, _ = run_python_tests(meta["wrong_solution"], chk["tests"])
    if bad:
        errs.append("wrong solution PASSES the tests (tests too weak)")
    stub_ok, _ = run_python_tests(f"def {chk['entrypoint']}(*a, **k):\n    raise NotImplementedError\n", chk["tests"])
    if stub_ok:
        errs.append("empty stub passes the tests")
    return errs


# ----------------------------------------------------------------------------- self-test of checkers + structure
def wrong_answer(item: dict[str, Any]) -> Any:
    kind, exp = item["checker"]["kind"], item["expected"]
    if kind == "numeric":
        return float(exp) + 1
    if kind == "tool_trace":
        return [] if exp else [{"tool": next(iter(item["checker"]["tools"])), "args": {}}]
    if kind == "set_match":
        base = list(exp) if isinstance(exp, list) else [exp]
        return [*base, 987654]
    return "zz-definitely-wrong-answer-zz"


def structural_errors(item: dict[str, Any], dataset_stem: str) -> list[str]:
    errs = [f"missing field {k}" for k in REQUIRED if k not in item]
    if errs:
        return errs
    if item["category"] not in CATEGORIES:
        errs.append(f"bad category {item['category']!r}")
    chk = item["checker"]
    if not isinstance(chk, dict) or chk.get("kind") not in CHECKERS:
        errs.append("bad checker kind")
    if item["licence"] != LICENCE:
        errs.append(f"licence must be {LICENCE}")
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(item["version"])):
        errs.append("version must be semver")
    if item["suite"] != dataset_stem:
        errs.append(f"suite {item['suite']!r} != file stem {dataset_stem!r}")
    if not str(item["id"]).startswith(item["suite"] + "-"):
        errs.append("id must start with '<suite>-'")
    if not isinstance(item["metadata"], dict):
        errs.append("metadata must be an object")
    if not str(item["prompt"]).strip():
        errs.append("empty prompt")
    return errs


def checker_selftest(item: dict[str, Any]) -> list[str]:
    chk = item["checker"]
    if chk["kind"] == "unit_tests":
        return []
    errs: list[str] = []
    if not check_answer(chk, item["expected"], item["expected"]):
        errs.append("checker rejects its own expected answer")
    if check_answer(chk, item["expected"], wrong_answer(item)):
        errs.append("checker accepts a wrong answer")
    if check_answer(chk, item["expected"], None):
        errs.append("checker accepts None")
    return errs


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    items = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                items.append(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"{path.name}:{n}: invalid JSON ({exc})") from exc
    return items


def validate_all(datasets_dir: Path, run_code: bool = True) -> dict[str, Any]:
    cache: dict[str, dict[str, dict[str, Any]]] = {}
    report: dict[str, Any] = {"suites": {}, "errors": [], "total_items": 0}
    seen_ids: set[str] = set()
    for path in sorted((datasets_dir / "evaluation").glob("*.jsonl")):
        try:
            items = load_jsonl(path)
        except ValueError as exc:
            report["errors"].append(str(exc))
            continue
        suite_errors = 0
        versions = {i.get("version") for i in items}
        categories = {i.get("category") for i in items}
        if len(versions) > 1 or len(categories) > 1:
            report["errors"].append(f"{path.name}: mixed versions/categories")
        for item in items:
            errs = structural_errors(item, path.stem)
            if not errs:
                if item["id"] in seen_ids:
                    errs.append("duplicate id")
                seen_ids.add(item["id"])
                errs += verify_item(item, datasets_dir, cache)
                errs += checker_selftest(item)
                if item["checker"]["kind"] == "unit_tests" and run_code:
                    errs += run_code_checks(item)
            for e in errs:
                report["errors"].append(f"{path.name}:{item.get('id')}: {e}")
            suite_errors += bool(errs)
        report["suites"][path.stem] = {"items": len(items), "failing_items": suite_errors,
                                       "checkers": sorted({i["checker"]["kind"] for i in items if "checker" in i}),
                                       "category": next(iter(categories), None)}
        report["total_items"] += len(items)
    for path in sorted((datasets_dir / "examples").glob("*.jsonl")):
        for item in load_jsonl(path):
            for e in [x for x in structural_errors(item, item.get("suite", "")) if "suite" not in x]:
                report["errors"].append(f"examples/{path.name}:{item.get('id')}: {e}")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--datasets-dir", type=Path, default=ROOT / "datasets")
    ap.add_argument("--no-code", action="store_true", help="skip executing code-task reference solutions")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    report = validate_all(args.datasets_dir, run_code=not args.no_code)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for name, s in report["suites"].items():
            print(f"{name:28s} items={s['items']:3d} failing={s['failing_items']} checkers={','.join(s['checkers'])}")
        for e in report["errors"]:
            print("ERROR", e)
        print(f"total items: {report['total_items']}  errors: {len(report['errors'])}")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
