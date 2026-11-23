"use client";
import { useEffect, useId, useRef, useState } from "react";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, Field, Input, LoadingState, Textarea, useToast } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { expApi, toErrorInfo } from "./api";
import { ExperimentForm } from "./ExperimentForm";
import { RunsPanel } from "./RunsPanel";
import { Json, KV, LoadError } from "./shared";
import { isLive, parseConfig, shortId, statusTone } from "./util";
import { useLoad } from "./use-load";

export function ExperimentDetail({ id, canWrite, canRun, onBack, onChanged }: { id: string; canWrite: boolean; canRun: boolean; onBack: () => void; onChanged: () => void }) {
  const { toast } = useToast();
  const exp = useLoad((s) => expApi.get(id, s), [id]);
  const [pollMs, setPollMs] = useState<number | null>(null);
  const runs = useLoad((s) => expApi.runs(id, s), [id], pollMs);
  const [editing, setEditing] = useState(false);
  const [running, setRunning] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [reproducing, setReproducing] = useState(false);

  const live = (runs.data ?? []).some((r) => isLive(r.state));
  const wasLive = useRef(false);
  useEffect(() => {
    setPollMs(live ? 3000 : null);
    if (wasLive.current && !live) { exp.reload(); onChanged(); }
    wasLive.current = live;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live]);

  const x = exp.data;
  const refreshAll = () => { exp.reload(); runs.reload(); onChanged(); };

  async function reproduce() {
    setReproducing(true);
    try {
      await expApi.reproduce(id);
      toast("Reproduction run started with the same seed and config", "ok");
      refreshAll();
    } catch (e) {
      const i = toErrorInfo(e);
      toast(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally {
      setReproducing(false);
    }
  }

  if (exp.error) return <div className="space-y-3"><Button onClick={onBack}>Back to registry</Button><LoadError error={exp.error} onRetry={exp.reload} /></div>;
  if (!x) return <div className="space-y-3"><Button onClick={onBack}>Back to registry</Button><LoadingState label="Loading experiment" lines={5} /></div>;

  const immutable = x.status === "completed";
  const succeeded = (runs.data ?? []).filter((r) => r.state === "succeeded");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-2">
          <Button size="sm" variant="ghost" onClick={onBack}>&larr; Back to registry</Button>
          <h2 className="text-xl font-semibold tracking-tight">{x.title}</h2>
          <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <Badge tone={statusTone(x.status)}>{x.status}</Badge>
            <span className="font-mono">{x.executor}</span>
            <span>{x.run_count} run{x.run_count === 1 ? "" : "s"}</span>
            {x.reproducible === null ? <span>not yet reproduced</span> : <Badge tone={x.reproducible ? "ok" : "danger"}>{x.reproducible ? "reproducible" : "not reproducible"}</Badge>}
            <span>created {formatDateTime(x.created_at)}</span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canWrite && x.status === "draft" && <Button onClick={() => setEditing(true)}>Edit</Button>}
          {canRun && !immutable && <Button variant="primary" onClick={() => setRunning(true)}>New run</Button>}
          {canRun && succeeded.length > 0 && <Button loading={reproducing} onClick={() => void reproduce()}>Reproduce</Button>}
          {canRun && !immutable && <Button disabled={succeeded.length === 0} title={succeeded.length === 0 ? "Needs at least one succeeded run" : undefined} onClick={() => setCompleting(true)}>Complete</Button>}
        </div>
      </div>
      {immutable && <p className="rounded-lg border border-line bg-white/3 p-3 text-sm text-muted">Completed on {formatDateTime(x.completed_at)}. This record is immutable. To change anything, register a new experiment.</p>}

      <Card>
        <CardHeader title="Design" />
        <dl className="grid gap-4 sm:grid-cols-2">
          <KV name="Question">{x.question}</KV>
          <KV name="Hypothesis">{x.hypothesis}</KV>
          <KV name="Baseline">{x.baseline || <span className="text-muted">none stated</span>}</KV>
          <KV name="Metrics">{x.metrics.length ? x.metrics.join(", ") : <span className="text-muted">none declared</span>}</KV>
          <KV name="Dataset version"><span className="font-mono text-xs">{x.dataset_version_id ?? "none pinned"}</span></KV>
          <KV name="References">{x.references.length ? <ul className="space-y-0.5">{x.references.map((r) => <li key={r} className="break-all">{r}</li>)}</ul> : <span className="text-muted">none</span>}</KV>
          {x.conclusion && <KV name="Conclusion">{x.conclusion}</KV>}
          {x.limitations && <KV name="Limitations">{x.limitations}</KV>}
        </dl>
        <details className="mt-4">
          <summary className="cursor-pointer text-xs text-muted hover:text-text">Configuration</summary>
          <div className="mt-2"><Json value={x.config} label="Experiment configuration" /></div>
        </details>
      </Card>

      <section aria-labelledby="runs-h" className="space-y-3">
        <h3 id="runs-h" className="flex items-center gap-2 text-sm font-semibold">Runs {live && <Badge tone="accent">updating</Badge>}</h3>
        {runs.error ? <LoadError error={runs.error} onRetry={runs.reload} /> : runs.loading && !runs.data ? <LoadingState label="Loading runs" lines={3} /> : !runs.data || runs.data.length === 0 ? (
          <EmptyState title="No runs yet" description="Results only appear after a run has executed. Nothing is estimated or pre-filled." action={canRun && !immutable ? <Button variant="primary" onClick={() => setRunning(true)}>New run</Button> : undefined} />
        ) : <RunsPanel runs={runs.data} />}
      </section>

      <ExperimentForm open={editing} existing={x} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); toast("Experiment updated", "ok"); refreshAll(); }} />
      <RunDialog open={running} id={id} baseConfig={x.config} onClose={() => setRunning(false)} onStarted={() => { setRunning(false); toast("Run submitted", "ok"); refreshAll(); }} />
      <CompleteDialog open={completing} id={id} runs={succeeded.map((r) => ({ id: r.id, seed: r.seed }))} onClose={() => setCompleting(false)} onDone={() => { setCompleting(false); toast("Experiment completed and locked", "ok"); refreshAll(); }} />
    </div>
  );
}

function RunDialog({ open, id, baseConfig, onClose, onStarted }: { open: boolean; id: string; baseConfig: Record<string, unknown>; onClose: () => void; onStarted: () => void }) {
  const formId = useId();
  const [seed, setSeed] = useState("0");
  const [overrides, setOverrides] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (open) { setSeed("0"); setOverrides(""); setErrors({}); setServerError(null); } }, [open]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    const n = Number(seed);
    if (seed.trim() === "" || !Number.isInteger(n)) errs.seed = "Seed must be a whole number.";
    const cfg = parseConfig(overrides);
    if (!cfg.ok) errs.overrides = cfg.error;
    setErrors(errs);
    if (Object.keys(errs).length || !cfg.ok) return;
    setSaving(true);
    setServerError(null);
    try {
      await expApi.startRun(id, n, cfg.value);
      onStarted();
    } catch (err) {
      const i = toErrorInfo(err);
      setServerError(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title="New run" description="Runs execute through the experiment executor. Results are stored exactly as the executor reports them."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form={formId} loading={saving}>Start run</Button></>}>
      <form id={formId} onSubmit={(e) => void submit(e)} noValidate className="space-y-4">
        {serverError && <p role="alert" className="text-sm text-danger">{serverError}</p>}
        <Field label="Seed" error={errors.seed} hint="Recorded with the run so it can be reproduced.">{(p) => <Input {...p} inputMode="numeric" value={seed} onChange={(e) => setSeed(e.target.value)} />}</Field>
        <Field label="Config overrides (JSON object)" error={errors.overrides} hint={`Merged over the experiment config${Object.keys(baseConfig).length ? ` (${Object.keys(baseConfig).join(", ")})` : ""}.`}>
          {(p) => <Textarea {...p} className="font-mono text-xs" spellCheck={false} value={overrides} onChange={(e) => setOverrides(e.target.value)} />}
        </Field>
      </form>
    </Dialog>
  );
}

function CompleteDialog({ open, id, runs, onClose, onDone }: { open: boolean; id: string; runs: { id: string; seed: number }[]; onClose: () => void; onDone: () => void }) {
  const formId = useId();
  const [conclusion, setConclusion] = useState("");
  const [limitations, setLimitations] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (open) { setConclusion(""); setLimitations(""); setPicked([]); setErrors({}); setServerError(null); } }, [open]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!conclusion.trim()) errs.conclusion = "State the conclusion.";
    if (!limitations.trim()) errs.limitations = "Limitations are required; a conclusion without stated limits is rejected.";
    if (picked.length === 0) errs.runs = "Choose at least one run the conclusion is based on.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setSaving(true);
    setServerError(null);
    try {
      await expApi.complete(id, { conclusion: conclusion.trim(), limitations: limitations.trim(), based_on_run_ids: picked });
      onDone();
    } catch (err) {
      const i = toErrorInfo(err);
      setServerError(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title="Complete experiment" description="Completing locks the record permanently. Edits afterwards are refused."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form={formId} loading={saving}>Complete and lock</Button></>}>
      <form id={formId} onSubmit={(e) => void submit(e)} noValidate className="max-h-[60vh] space-y-4 overflow-y-auto pr-1">
        {serverError && <p role="alert" className="text-sm text-danger">{serverError}</p>}
        <Field label="Conclusion" error={errors.conclusion}>{(p) => <Textarea {...p} maxLength={4000} value={conclusion} onChange={(e) => setConclusion(e.target.value)} />}</Field>
        <Field label="Limitations" error={errors.limitations}>{(p) => <Textarea {...p} maxLength={4000} value={limitations} onChange={(e) => setLimitations(e.target.value)} />}</Field>
        <fieldset aria-describedby={errors.runs ? `${formId}-re` : undefined}>
          <legend className="text-xs font-medium text-muted">Based on runs</legend>
          <div className="mt-2 space-y-1.5">
            {runs.map((r) => (
              <label key={r.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-accent" checked={picked.includes(r.id)} onChange={(e) => setPicked((xs) => e.target.checked ? [...xs, r.id] : xs.filter((v) => v !== r.id))} />
                <span className="font-mono text-xs">{shortId(r.id)}</span><span className="text-xs text-muted">seed {r.seed}</span>
              </label>
            ))}
          </div>
          {errors.runs && <p id={`${formId}-re`} className="mt-1 text-xs text-danger">{errors.runs}</p>}
        </fieldset>
      </form>
    </Dialog>
  );
}
