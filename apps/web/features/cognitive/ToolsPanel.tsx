"use client";
import { useState, type FormEvent } from "react";
import { Badge, Button, Card, CardHeader, Field, Input, Textarea } from "@/components/ui";
import { cognitiveApi } from "./api";
import { LoadError, Stat } from "./Shared";
import { useAction } from "./use-load";
import { num, splitLines, uncertaintyBand, UUID_RE } from "./util";

export function UncertaintyPanel({ canRun }: { canRun: boolean }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [samples, setSamples] = useState("");
  const [evidence, setEvidence] = useState("");
  const act = useAction(cognitiveApi.uncertainty);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void act.run({ question, answer, samples: splitLines(samples), evidence_ids: splitLines(evidence) });
  };
  const r = act.data;
  return (
    <Card>
      <CardHeader title="Uncertainty estimate" description="A labelled heuristic from sample agreement, evidence coverage and hedging language. It is not a probability of being correct unless the result says it is calibrated." />
      <form onSubmit={submit} className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-4">
          <Field label="Question (optional)">{(p) => <Input {...p} value={question} maxLength={4000} onChange={(e) => setQuestion(e.target.value)} />}</Field>
          <Field label="Answer to assess">{(p) => <Textarea {...p} required value={answer} maxLength={20000} onChange={(e) => setAnswer(e.target.value)} />}</Field>
        </div>
        <div className="space-y-4">
          <Field label="Other sampled answers" hint="One per line, up to 10.">{(p) => <Textarea {...p} value={samples} onChange={(e) => setSamples(e.target.value)} />}</Field>
          <Field label="Evidence ids" hint="Memory or document ids, one per line, up to 50.">{(p) => <Textarea {...p} className="min-h-16" value={evidence} onChange={(e) => setEvidence(e.target.value)} />}</Field>
        </div>
        <div className="lg:col-span-2">
          <Button type="submit" variant="primary" loading={act.pending} disabled={!canRun || !answer.trim() || splitLines(samples).length > 10 || splitLines(evidence).length > 50}>Estimate uncertainty</Button>
          {!canRun && <p className="mt-2 text-xs text-warm">Requires the cognitive:run permission.</p>}
        </div>
      </form>
      <div aria-live="polite" className="mt-4">
        {act.error && <LoadError error={act.error} what="uncertainty estimate" perm="cognitive:run" />}
        {r && (
          <div className="space-y-3 rounded-lg border border-line p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={uncertaintyBand(r.uncertainty) === "high" ? "warm" : "accent"}>{uncertaintyBand(r.uncertainty)} uncertainty</Badge>
              <Badge tone={r.calibrated ? "ok" : "neutral"}>{r.calibrated ? `calibrated on ${r.calibration_n} records` : "heuristic, not calibrated"}</Badge>
            </div>
            <div role="meter" aria-label="Uncertainty" aria-valuemin={0} aria-valuemax={1} aria-valuenow={r.uncertainty} className="h-2 w-full overflow-hidden rounded-full bg-white/8">
              <div className="h-full bg-linear-to-r from-accent to-accent-2" style={{ width: `${Math.round(r.uncertainty * 100)}%` }} />
            </div>
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Stat label="Uncertainty" value={num(r.uncertainty, 2)} />
              {Object.entries(r.signals).map(([k, v]) => <Stat key={k} label={k.replace(/_/g, " ")} value={num(v, 2)} />)}
            </dl>
            <p className="text-sm text-text">{r.explanation}</p>
            <p className="text-xs text-muted">Method: {r.method}</p>
          </div>
        )}
      </div>
    </Card>
  );
}

const VERDICT_TONE = { covered: "ok", partial: "warm", not_covered: "danger", unknown: "neutral" } as const;

export function KnowledgeLimitsPanel({ canRun }: { canRun: boolean }) {
  const [query, setQuery] = useState("");
  const act = useAction(cognitiveApi.knowledgeLimits);
  const r = act.data;
  return (
    <Card>
      <CardHeader title="Knowledge-limit report" description="Checks what stored memory and documents can and cannot support for a question. Retrieval coverage, not understanding." />
      <form onSubmit={(e) => { e.preventDefault(); void act.run(query); }} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="flex-1"><Field label="Question to check">{(p) => <Input {...p} required maxLength={2000} value={query} onChange={(e) => setQuery(e.target.value)} />}</Field></div>
        <Button type="submit" variant="primary" loading={act.pending} disabled={!canRun || !query.trim()}>Check coverage</Button>
      </form>
      {!canRun && <p className="mt-2 text-xs text-warm">Requires the cognitive:run permission.</p>}
      <div aria-live="polite" className="mt-4">
        {act.error && <LoadError error={act.error} what="knowledge-limit report" perm="cognitive:run" />}
        {r && (
          <div className="space-y-3 rounded-lg border border-line p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={VERDICT_TONE[r.verdict]}>{r.verdict.replace("_", " ")}</Badge>
              {r.verdict === "unknown" && <span className="text-xs text-warm">Retrieval is unavailable, so coverage could not be measured.</span>}
            </div>
            <dl className="grid grid-cols-3 gap-4">
              <Stat label="Memory hits" value={r.memory_hits} /><Stat label="Document hits" value={r.document_hits} /><Stat label="Best score" value={num(r.best_score)} />
            </dl>
            <p className="text-sm text-text">{r.explanation}</p>
            {r.gaps.length > 0 && <div><h3 className="text-xs font-medium text-muted">Gaps</h3><ul className="mt-1 list-disc space-y-1 pl-4 text-sm">{r.gaps.map((g) => <li key={g}>{g}</li>)}</ul></div>}
            {r.top_sources.length > 0 && (
              <div><h3 className="text-xs font-medium text-muted">Top sources</h3>
                <ul className="mt-1 space-y-1 text-xs text-muted">{r.top_sources.map((s, i) => <li key={i} className="break-words font-mono">{JSON.stringify(s)}</li>)}</ul></div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

export function TracePanel({ canRun }: { canRun: boolean }) {
  const [kind, setKind] = useState<"run_id" | "task_id">("task_id");
  const [id, setId] = useState("");
  const act = useAction(cognitiveApi.traceSummary);
  const valid = UUID_RE.test(id.trim());
  const r = act.data;
  return (
    <Card>
      <CardHeader title="Trace summary" description="A step summary derived from stored messages and steps of a task or agent run. Raw chain of thought is never stored or shown." />
      <form onSubmit={(e) => { e.preventDefault(); void act.run({ [kind]: id.trim() }); }} className="grid gap-3 sm:grid-cols-[10rem_1fr_auto] sm:items-end">
        <Field label="Source">{(p) => (
          <select {...p} value={kind} onChange={(e) => setKind(e.target.value as "run_id" | "task_id")} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text">
            <option value="task_id">Task</option><option value="run_id">Agent run</option>
          </select>
        )}</Field>
        <Field label="Identifier (UUID)" error={id && !valid ? "Enter a valid UUID." : null}>{(p) => <Input {...p} value={id} onChange={(e) => setId(e.target.value)} className="font-mono" />}</Field>
        <Button type="submit" variant="primary" loading={act.pending} disabled={!canRun || !valid}>Summarise</Button>
      </form>
      {!canRun && <p className="mt-2 text-xs text-warm">Requires the cognitive:run permission.</p>}
      <div aria-live="polite" className="mt-4">
        {act.error && <LoadError error={act.error} what="trace summary" perm="cognitive:run" />}
        {r && (
          <div className="space-y-3 rounded-lg border border-line p-4">
            <div className="flex flex-wrap gap-2"><Badge tone="accent">{r.source}</Badge><Badge>{r.raw_reasoning_included ? "raw reasoning included" : "summary only, no raw reasoning"}</Badge></div>
            <p className="text-sm text-text">{r.summary}</p>
            {r.steps.length === 0 ? <p className="text-sm text-muted">No stored steps for this record.</p> : (
              <ol className="space-y-2">
                {r.steps.map((s, i) => (
                  <li key={i} className="rounded-md border border-line px-3 py-2 text-sm">
                    <span className="font-mono text-xs text-muted">#{String(s.index ?? i + 1)}</span>{" "}
                    <span className="font-medium text-text">{String(s.actor ?? "")}</span>{" "}
                    <span className="text-muted">{String(s.action ?? "")}</span>
                    {s.outcome != null && <p className="mt-1 break-words text-xs text-muted">{String(s.outcome)}</p>}
                  </li>
                ))}
              </ol>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
