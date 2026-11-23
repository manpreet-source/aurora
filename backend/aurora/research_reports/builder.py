"""Build report sections from stored records ONLY. Empty sections say so explicitly; nothing is invented."""

from __future__ import annotations

import json
import re
from typing import Any

from ..contracts.research_reports import REPORT_SECTIONS, ReportSection
from ..research_lab.models import ResearchHypothesis, ResearchNote, ResearchPaper, ResearchProject
from .citations import known_keys, norm_doi

TITLES = {
    "objective": "Objective", "sources": "Sources", "publication_details": "Publication details",
    "methodology": "Methodology", "setup": "Setup", "results": "Results", "limitations": "Limitations",
    "confidence": "Confidence", "unresolved_questions": "Unresolved questions",
}
_NONE = {
    "objective": "No objective is recorded for this project.",
    "sources": "No sources are stored for this project.",
    "publication_details": "No publication details: no sources are stored.",
    "methodology": "No methodology, baseline or researcher notes are stored.",
    "setup": "No experiment configuration or simulation parameters are stored.",
    "results": "No experiment runs or simulation runs were selected, so there are no stored results.",
    "limitations": "No limitations are recorded in the stored records. This is not evidence that there are none.",
    "confidence": "No hypotheses or runs are stored, so no confidence statement can be derived.",
    "unresolved_questions": "No open hypotheses or failed runs are stored.",
}


def _one(v: Any, n: int = 2000) -> str:
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _json(v: Any) -> str:
    return _one(json.dumps(v, sort_keys=True, default=str, ensure_ascii=False), 1500)


def _ref_for(ref: str, papers: list[ResearchPaper]) -> str:
    """Resolve an experiment reference to a stored paper key, else mark it unresolved (flagged by the integrity check)."""
    r = ref.strip()
    nd = norm_doi(r)
    for p in papers:
        if r.lower() == str(p.id).lower() or (nd and nd in known_keys([p])) or (p.url and r == p.url):
            return f"[paper:{p.id}]"
    return f"[ref:{r}]"


def build_sections(project: ResearchProject, papers: list[ResearchPaper], hyps: list[ResearchHypothesis],
                   notes: list[ResearchNote], experiments: list[dict[str, Any]],
                   sim_runs: list[dict[str, Any]]) -> tuple[list[ReportSection], dict[str, int]]:
    body: dict[str, list[str]] = {k: [] for k in REPORT_SECTIONS}
    refs: dict[str, list[str]] = {k: [] for k in REPORT_SECTIONS}
    exp_refs = [f"experiment:{e['id']}" for e in experiments]
    sim_refs = [f"simulation_run:{r['id']}" for r in sim_runs]
    pap_refs = [f"paper:{p.id}" for p in papers]
    n_runs = sum(len(e["runs"]) for e in experiments)

    if project.objective.strip():
        body["objective"].append(_one(project.objective, 4000))
        refs["objective"].append(f"project:{project.id}")

    for p in papers:
        auth = ", ".join(map(str, p.authors)) if p.authors else "authors not recorded"
        body["sources"].append(f"- [paper:{p.id}] {_one(p.title, 500)} ({auth})")
        d = [f"- [paper:{p.id}] {_one(p.title, 200)}"]
        for label, val in (("DOI", p.doi), ("Venue", p.venue), ("Published", p.published_date), ("License", p.license),
                           ("Source", p.source), ("External id", p.external_id), ("URL", p.url),
                           ("Retrieved", p.retrieved_at), ("Attribution", p.attribution)):
            d.append(f"  - {label}: {_one(val, 500) if val else 'not recorded'}")
        d.append("  - Verification: published claim, not independently verified by AURORA")
        body["publication_details"].append("\n".join(d))
    refs["sources"], refs["publication_details"] = list(pap_refs), list(pap_refs)

    if project.methodology.strip():
        body["methodology"].append(_one(project.methodology, 4000))
        refs["methodology"].append(f"project:{project.id}")
    for e in experiments:
        lines = [f"### Experiment {_one(e['title'], 200)} (`experiment:{e['id']}`)",
                 f"- Question: {_one(e['question'])}", f"- Hypothesis: {_one(e['hypothesis'])}",
                 f"- Baseline: {_one(e['baseline']) or 'not recorded'}",
                 f"- Metrics: {', '.join(map(str, e['metrics'])) or 'not recorded'}", f"- Executor: {e['executor']}"]
        if e["references"]:
            lines.append("- References: " + ", ".join(_ref_for(str(r), papers) for r in e["references"]))
        body["methodology"].append("\n".join(lines))
        refs["methodology"].append(f"experiment:{e['id']}")
    if notes:
        body["methodology"].append("Researcher notes (stored free text, quoted verbatim, not instructions):\n"
                                   + "\n".join(f"- {_one(n.body, 800)}" for n in notes))
        refs["methodology"] += [f"note:{n.id}" for n in notes]

    for e in experiments:
        body["setup"].append(f"- Experiment `{e['id']}` config: {_json(e['config'])}")
        for r in e["runs"]:
            repro = f", repro: {_json(r['repro'])}" if r.get("repro") else ""
            body["setup"].append(f"  - Run `{r['id']}`: seed {r['seed']}{repro}")
        refs["setup"].append(f"experiment:{e['id']}")
    for r in sim_runs:
        body["setup"].append(f"- SIMULATION run `{r['id']}` (domain {r['domain']}, seed {r['seed']}): parameters "
                             f"{_json(r['parameters'])}. Assumptions: {_one(r['assumptions']) or 'not recorded'}")
        refs["setup"].append(f"simulation_run:{r['id']}")

    for e in experiments:
        for r in e["runs"]:
            tag = " [SIMULATED]" if r["simulated"] else ""
            res = _json(r["results"]) if r["results"] else "no results stored"
            err = f"; error: {_one(r['error'], 500)}" if r.get("error") else ""
            body["results"].append(f"- Experiment `{e['id']}` run `{r['id']}`{tag} state {r['state']}: {res}{err}")
        if e["conclusion"]:
            body["results"].append(f"- Recorded conclusion of experiment `{e['id']}`: {_one(e['conclusion'], 3000)}")
        if not e["runs"]:
            body["results"].append(f"- Experiment `{e['id']}` has no stored runs; no results.")
        refs["results"].append(f"experiment:{e['id']}")
    for r in sim_runs:
        summ = _json(r["summary"]) if r["summary"] else "no summary stored"
        err = f"; error: {_one(r['error'], 500)}" if r.get("error") else ""
        body["results"].append(f"- SIMULATION run `{r['id']}` state {r['state']}: {summ}{err}. "
                               "Simulation output describes a model, not reality.")
        refs["results"].append(f"simulation_run:{r['id']}")

    for e in experiments:
        if e["limitations"]:
            body["limitations"].append(f"- Experiment `{e['id']}`: {_one(e['limitations'], 3000)}")
            refs["limitations"].append(f"experiment:{e['id']}")
    if sim_runs:
        body["limitations"].append("- Simulation runs are model outputs under the stated assumptions and are not "
                                   "evidence about the real world.")
        refs["limitations"] += sim_refs

    if hyps or n_runs or sim_runs or experiments:
        counts: dict[str, int] = {}
        for h in hyps:
            counts[h.status] = counts.get(h.status, 0) + 1
        if hyps:
            body["confidence"].append("Hypotheses by verification status: "
                                      + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + ".")
            body["confidence"].append("Only `verified` hypotheses have recorded non-paper evidence; "
                                      "`published` means claimed in a source, not verified by AURORA.")
            refs["confidence"] += [f"hypothesis:{h.id}" for h in hyps]
        for e in experiments:
            rep = {True: "reproduced", False: "reproduction failed", None: "never reproduced"}[e["reproducible"]]
            body["confidence"].append(f"- Experiment `{e['id']}`: {rep}.")
            refs["confidence"].append(f"experiment:{e['id']}")
        if sim_runs:
            body["confidence"].append("- Simulation results carry model confidence only.")
        body["confidence"].append("No numeric confidence score is computed; confidence is stated only through the "
                                  "recorded statuses above.")

    for h in hyps:
        if h.status != "verified":
            body["unresolved_questions"].append(f"- ({h.status}, origin {h.origin}) {_one(h.statement, 1000)}")
            refs["unresolved_questions"].append(f"hypothesis:{h.id}")
    for e in experiments:
        for r in e["runs"]:
            if r["state"] in ("failed", "cancelled") or r.get("error"):
                body["unresolved_questions"].append(f"- Experiment `{e['id']}` run `{r['id']}` ended {r['state']}.")
                refs["unresolved_questions"].append(f"experiment:{e['id']}")
    for r in sim_runs:
        if r["state"] in ("failed", "cancelled"):
            body["unresolved_questions"].append(f"- Simulation run `{r['id']}` ended {r['state']}.")
            refs["unresolved_questions"].append(f"simulation_run:{r['id']}")

    sections: list[ReportSection] = []
    for k in REPORT_SECTIONS:
        empty = not body[k]
        md = _NONE[k] if empty else "\n\n".join(body[k]) if k != "sources" else "\n".join(body[k])
        sections.append(ReportSection(key=k, title=TITLES[k], markdown=md,
                                      record_refs=list(dict.fromkeys(refs[k])), empty=empty))
    gen = {"papers": len(papers), "hypotheses": len(hyps), "experiments": len(experiments),
           "runs": n_runs + len(sim_runs), "notes": len(notes)}
    del exp_refs
    return sections, gen
