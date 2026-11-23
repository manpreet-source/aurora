"""Run comparison and the regression gate (pure functions over score snapshots + per-item verdicts)."""

from __future__ import annotations

from typing import Literal

from ..contracts.eval_bench import CompareRunsOut, GateOut, SuiteDelta, SuiteScore

Verdicts = dict[str, dict[str, str]]  # suite_key -> item_id -> verdict


def _delta(key: str, a: SuiteScore | None, b: SuiteScore | None, va: Verdicts, vb: Verdicts) -> SuiteDelta:
    sa, sb = (a.score if a else None), (b.score if b else None)
    ia, ib = va.get(key, {}), vb.get(key, {})
    reg = sorted(i for i, v in ia.items() if v == "passed" and ib.get(i) == "failed")
    imp = sorted(i for i, v in ia.items() if v == "failed" and ib.get(i) == "passed")
    return SuiteDelta(suite_key=key, score_a=sa, score_b=sb, delta=(sb - sa) if sa is not None and sb is not None else None,
                      regressed_items=reg, improved_items=imp)


def compare(run_a, run_b, sa: list[SuiteScore], sb: list[SuiteScore], va: Verdicts, vb: Verdicts, *,  # noqa: ANN001
            seed_a: int, seed_b: int, sim_a: bool, sim_b: bool) -> CompareRunsOut:
    ma, mb = {s.suite_key: s for s in sa}, {s.suite_key: s for s in sb}
    notes: list[str] = []
    comparable = True
    if seed_a != seed_b:
        comparable = False
        notes.append(f"seeds differ ({seed_a} vs {seed_b})")
    for k in sorted(set(ma) ^ set(mb)):
        comparable = False
        notes.append(f"suite {k} is present in only one run")
    for k in sorted(set(ma) & set(mb)):
        if ma[k].version != mb[k].version:
            comparable = False
            notes.append(f"suite {k} version differs ({ma[k].version} vs {mb[k].version})")
        elif ma[k].total != mb[k].total:
            comparable = False
            notes.append(f"suite {k} was run on different item counts ({ma[k].total} vs {mb[k].total})")
    if sim_a or sim_b:
        notes.append("at least one run was answered by a simulated/fallback model: deltas are not capability evidence")
    deltas = [_delta(k, ma.get(k), mb.get(k), va, vb) for k in sorted(set(ma) | set(mb))]
    return CompareRunsOut(run_a=run_a, run_b=run_b, deltas=deltas, comparable=comparable, notes=notes)


def gate(base: list[SuiteScore], cand: list[SuiteScore], vbase: Verdicts, vcand: Verdicts, *, max_regression: float,
         require_same_versions: bool, sim_base: bool, sim_cand: bool) -> GateOut:
    mb, mc = {s.suite_key: s for s in base}, {s.suite_key: s for s in cand}
    deltas = [_delta(k, mb.get(k), mc.get(k), vbase, vcand) for k in sorted(set(mb) | set(mc))]
    reasons: list[str] = []
    failed = False
    compared = 0
    for k, b in sorted(mb.items()):
        c = mc.get(k)
        if b.score is None:
            reasons.append(f"{k}: baseline has no executed items; not comparable")
            continue
        if c is None:
            failed = True
            reasons.append(f"{k}: suite missing from candidate run")
            continue
        if b.version != c.version:
            msg = f"{k}: suite version differs ({b.version} vs {c.version})"
            if require_same_versions:
                failed = True
            reasons.append(msg + ("" if require_same_versions else " (allowed)"))
            if require_same_versions:
                continue
        if c.score is None:
            reasons.append(f"{k}: candidate executed no items (errors={c.errors}); not comparable")
            continue
        compared += 1
        drop = b.score - c.score
        if drop > max_regression + 1e-12:
            failed = True
            reasons.append(f"{k}: score dropped {drop:.4f} ({b.score:.4f} -> {c.score:.4f}), allowed {max_regression:.4f}")
    if sim_base != sim_cand:
        reasons.append("baseline and candidate differ in simulated status: not comparable")
        verdict: Literal["pass", "fail", "inconclusive"] = "fail" if failed else "inconclusive"
    elif failed:
        verdict = "fail"
    elif compared == 0:
        reasons.append("nothing comparable was executed")
        verdict = "inconclusive"
    else:
        verdict = "pass"
        reasons.append(f"{compared} suite(s) within the allowed regression")
    if sim_base or sim_cand:
        reasons.append("simulated/fallback model involved: result is not capability evidence")
    return GateOut(passed=verdict == "pass", verdict=verdict, deltas=deltas, reasons=reasons)
