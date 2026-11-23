# AURORA datasets

All content here is **original work released under CC0-1.0** (public domain dedication). No third-party data, no scraped text,
no model-generated answers. The retrieval corpus is entirely fictional ("Port Halden" does not exist).

## Layout

| Path | Contents |
|---|---|
| `evaluation/<suite>.jsonl` | Benchmark suites, one JSON item per line (format: `backend/aurora/contracts/eval_bench.py`). File stem = suite key. |
| `corpora/port_halden.jsonl` | Small fictional corpus used by `retrieval_qa` (id, title, text, licence, provenance). |
| `examples/sample_items.jsonl` | Format illustration only; never loaded as a suite. |

## Suites (version 1.0.0, 176 items)

| Suite | Category | Items | Checkers | How the answer is made checkable |
|---|---|---|---|---|
| `math_arithmetic` | math | 40 | numeric | Expression re-evaluated by a safe AST evaluator. |
| `math_algebra` | math | 22 | numeric, set_match | Linear solutions and quadratic roots verified by substitution. |
| `reasoning_logic` | reasoning | 24 | exact | Ordering puzzles brute-forced to exactly one solution; entailment items decided by truth table. |
| `reasoning_sequences` | reasoning | 18 | numeric, set_match | Primes, intersections, sorting, distinct counts, anagrams recomputed. |
| `long_horizon_state` | long_horizon | 16 | numeric, regex | 9-16 step register programs and grid walks with blocked cells replayed by a simulator; prompt re-rendered from the spec. |
| `retrieval_qa` | retrieval | 20 | contains, regex | Answer text located in the gold passage; 4 unanswerable items verified to lack the key terms in every included passage. Passages are embedded in the prompt. |
| `tool_use_scenarios` | tool_use | 12 | tool_trace | Declared tool schemas; expected call traces validated against them. Includes no-tool, unknown-tool and missing-argument cases. |
| `error_recovery` | error_recovery | 14 | numeric, exact(json), set_match, tool_trace | Backoff, retry classification, circuit breaker, saga compensation, JSON repair recomputed; two judgement items carry a written rationale (`verify.type = reviewed`). |
| `coding_python` | coding | 10 | unit_tests | Reference solution passes the tests; a plausible wrong solution and an empty stub both FAIL them. |

## Item format

```json
{"id": "<suite>-NNN", "suite": "<suite>", "version": "1.0.0", "category": "math", "prompt": "...",
 "checker": {"kind": "numeric", "abs_tol": 0}, "expected": 42, "licence": "CC0-1.0", "metadata": {"verify": {...}}}
```

Kind-specific checker fields (reference semantics: `check_answer` in `scripts/validate_datasets.py`):

* `exact`: `case_sensitive` (default false), `normalize: "json"` (compare parsed JSON). Whitespace is collapsed.
* `numeric`: `abs_tol`, `rel_tol`. Thousands separators and a trailing period in the answer are tolerated.
* `regex`: `pattern`, `flags` (subset of `ims`); `re.search`.
* `contains`: `values`, `mode` (`all`|`any`), `case_sensitive`.
* `set_match`: `ordered` (default false). The answer may be a JSON list or comma-separated text.
* `tool_trace`: `tools` (name -> `{required: [...]}`), `ordered`, `args_regex` (`"<call index>.<arg>"` -> full-match regex). Unknown tools, missing required args and extra/missing calls fail.
* `unit_tests`: `language` (python), `entrypoint`, `tests` (a script that does `from solution import <entrypoint>` and asserts; exit code 0 = pass, ends by printing `ok`).

`metadata.verify` describes how the dataset author's validator re-derives the answer. `metadata.reference_solution` and
`metadata.wrong_solution` (coding items) and the `expected` field must **never be shown to the model under test**.

## Validation

```
.venv/bin/python scripts/validate_datasets.py          # all suites; --no-code skips executing coding items; --json
```

The validator exits non-zero on any structural, checker-self-test or recomputation failure. It executes only the dataset
author's own reference/wrong solutions (subprocess, timeout). **Model-generated code must only be executed through the
sandbox module** (`sandbox.run.eval`); the runner must never use the validator's subprocess for that.

## Provenance and limits

* Authored for AURORA by the project; arithmetic/puzzle items are generated with a fixed seed and verified by recomputation.
* These are small smoke-scale benchmarks, not standard published benchmarks; scores are not comparable to external leaderboards.
  Small item counts mean wide confidence intervals; treat scores of fallback/stub models as simulated, not capability evidence.
* Contamination caveat: the items are public in this repository.
