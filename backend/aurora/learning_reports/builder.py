"""Pure report assembly from collected records (no invented numbers)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..contracts.learning_reports import Period
from . import collect
from .collect import MAX_REFS

PERIOD_DAYS = {Period.daily: 1, Period.weekly: 7, Period.monthly: 30}
EMPTY_SUMMARY = "Nothing ran in this period: no learning jobs, validated records, evaluations or attributed usage were recorded."


def period_bounds(period: Period, anchor: date) -> tuple[datetime, datetime]:
    """[start, end) in UTC; the period ends at the end of the anchor date (trailing 1/7/30 days)."""
    end = datetime(anchor.year, anchor.month, anchor.day, tzinfo=UTC) + timedelta(days=1)
    return end - timedelta(days=PERIOD_DAYS[period]), end


def build(db: Session, tenant_id: uuid.UUID, period: Period, anchor: date) -> dict[str, Any]:
    start, end = period_bounds(period, anchor)
    jobs = collect.collect_jobs(db, tenant_id, start, end)
    val = collect.collect_validation(db, tenant_id, start, end)
    ev = collect.collect_evals(db, tenant_id, start, end)
    use = collect.collect_usage(db, tenant_id, start, end, jobs["task_ids"])
    sources = jobs["sources_processed"] or val["distinct_sources"]
    metrics = {"jobs_run": jobs["jobs_run"], "jobs_failed": jobs["jobs_failed"], "sources_processed": sources,
               "records_created": val["created"], "records_rejected": val["rejected"],
               "top_reject_reasons": val["reasons"], "evaluations_run": ev["runs"], "latest_scores": ev["latest_scores"],
               "cost_usd": use["cost_usd"], "tokens": use["tokens"], "simulated_requests": use["simulated"]}
    empty = not (jobs["jobs_run"] or val["created"] or val["rejected"] or ev["runs"] or use["calls"])
    unavailable = [n for n, d in (("learning jobs (task engine)", jobs), ("validation records", val),
                                  ("evaluation runs", ev), ("usage ledger", use)) if not d["available"]]
    span = f"{start.date().isoformat()} to {(end - timedelta(days=1)).date().isoformat()} (UTC)"
    sections: list[dict[str, Any]] = []
    if empty:
        summary = EMPTY_SUMMARY
        sections.append({"title": "Status", "markdown": f"{EMPTY_SUMMARY}\n\nPeriod: {span}.", "record_refs": []})
    else:
        summary = (f"{jobs['jobs_run']} job(s) run ({jobs['jobs_failed']} failed), {val['created']} record(s) accepted, "
                   f"{val['rejected']} rejected, {ev['runs']} evaluation run(s), cost ${use['cost_usd']:.4f} "
                   f"over {span}.")
        kinds = "\n".join(f"- `{k}`: {n}" for k, n in sorted(jobs["by_kind"].items())) or "- none"
        sections.append({"title": "Jobs", "markdown": f"Jobs run: {jobs['jobs_run']}, failed: {jobs['jobs_failed']}. "
                         f"Sources processed (as reported by job results): {sources}.\n\n{kinds}",
                         "record_refs": jobs["task_ids"][:MAX_REFS]})
        rr = "\n".join(f"- {r['reason']} ({r['count']})" for r in val["reasons"]) or "- none recorded"
        sections.append({"title": "Knowledge validation", "markdown": f"Accepted: {val['created']}. Rejected: "
                         f"{val['rejected']}.\n\nTop reject reasons:\n{rr}", "record_refs": val["refs"][:MAX_REFS]})
        sc = "\n".join(f"- {s['suite']}: {s['score']:.3f} (run `{s['run_id']}`)"
                       + (" [SIMULATED: deterministic fallback, not capability evidence]" if s["simulated"] else "")
                       for s in ev["latest_scores"]) or "- no executed suite scores"
        sections.append({"title": "Evaluations", "markdown": f"Evaluation runs: {ev['runs']}.\n\nLatest executed scores:\n{sc}",
                         "record_refs": ev["refs"][:MAX_REFS]})
        sections.append({"title": "Cost and usage", "markdown": f"Usage attributed to this period's learning/evaluation tasks: "
                         f"{use['calls']} call(s), {use['tokens']} tokens, ${use['cost_usd']:.4f}; "
                         f"{use['simulated']} simulated (stub/fallback) request(s).", "record_refs": []})
    if unavailable:
        sections.append({"title": "Data sources unavailable",
                         "markdown": "These sources are not available in this deployment, so they contribute nothing: "
                         + ", ".join(unavailable) + ".", "record_refs": []})
    return {"period_start": start, "period_end": end, "empty": empty, "summary": summary, "metrics": metrics,
            "sections": sections}


def render_markdown(title: str, period: str, start: datetime, end: datetime, empty: bool, summary: str,
                    metrics: dict[str, Any], sections: list[dict[str, Any]], created_at: datetime) -> str:
    out = [f"# {title}", "", f"- Period: {period} ({start.isoformat()} to {end.isoformat()})",
           f"- Generated: {created_at.isoformat()}", f"- Empty: {'yes' if empty else 'no'}", "", "## Summary", "", summary, ""]
    if not empty:
        out += ["## Metrics", ""] + [f"- {k}: {v}" for k, v in metrics.items() if not isinstance(v, list)] + [""]
    for s in sections:
        out += [f"## {s['title']}", "", s["markdown"], ""]
    return "\n".join(out)
