"use client";
import { useEffect, useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime, formatRelative } from "@/lib/format";
import { selfApi, toErr, useLoad, usePaged, type ErrInfo, type JobOut, type JobState, type ModelStage, type ModelVersionOut } from "./api";
import { ApprovalPicker, AvailabilityBadge, ErrBox, Json, LoadingState, LoadMore, label, Metrics, mono, Select, SimBadge } from "./shared";

export interface TrainCaps { run: boolean; manage: boolean }
const jobTone: Record<JobState, BadgeTone> = { queued: "neutral", running: "accent", succeeded: "ok", failed: "danger", cancelled: "warm" };
const STAGES: ModelStage[] = ["candidate", "validated", "active", "retired"];

export function TrainingPanel({ caps }: { caps: TrainCaps }) {
  return (
    <div className="space-y-6">
      <p className="rounded-(--radius-card) border border-warm/30 bg-warm/5 px-4 py-3 text-sm text-muted">
        <Badge tone="warm" className="mr-2">demo scale</Badge>
        Training here uses a small CPU text classifier for demonstration. It does not train, fine-tune or replace any language model, and GPU trainers are listed as unavailable unless real hardware is detected. Registry stages only move a pointer; they never change the models the gateway calls.
      </p>
      <Trainers />
      <Jobs caps={caps} />
      <Models caps={caps} />
    </div>
  );
}

function Trainers() {
  const t = useLoad((s) => selfApi.trainers(s), "trainers");
  return (
    <Card>
      <CardHeader title="Trainer plugins" description="Availability is reported by the server at runtime." />
      {t.loading && !t.data ? <LoadingState label="Loading trainers" lines={2} /> : t.error && !t.data ? <ErrBox error={t.error} onRetry={t.reload} /> :
        !t.data || t.data.length === 0 ? <EmptyState title="No trainers registered" /> : (
        <ul className="grid gap-3 sm:grid-cols-2">{t.data.map((x) => (
          <li key={x.name} className="rounded-lg border border-line p-3">
            <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{x.name}</span><AvailabilityBadge a={x.availability} />{x.requires_gpu && <Badge>needs GPU</Badge>}</div>
            <p className="mt-1 text-xs text-muted">{x.description}</p>{x.detail && <p className="mt-1 text-xs text-warm">{x.detail}</p>}
          </li>))}</ul>
      )}
    </Card>
  );
}

function Jobs({ caps }: { caps: TrainCaps }) {
  const [state, setState] = useState("");
  const [creating, setCreating] = useState(false);
  const [sel, setSel] = useState<JobOut | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const { toast } = useToast();
  const p = usePaged((c, s) => selfApi.jobs({ cursor: c, state: state || undefined }, s), `jobs:${state}`);
  const active = p.items.some((j) => j.state === "queued" || j.state === "running");
  const { reload } = p;
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => { if (!document.hidden) reload(); }, 4000);
    return () => clearInterval(t);
  }, [active, reload]);

  async function cancel(j: JobOut) {
    setBusy(j.id);
    try { await selfApi.cancelJob(j.id); toast("Job cancelled.", "ok"); p.reload(); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Training jobs" description="Datasets are validated and leakage-checked before a job may run."
        actions={<div className="flex items-end gap-2"><Select label="State" value={state} onChange={setState} options={[["", "All"], ["queued", "Queued"], ["running", "Running"], ["succeeded", "Succeeded"], ["failed", "Failed"], ["cancelled", "Cancelled"]]} />{caps.run && <Button variant="primary" onClick={() => setCreating(true)}>New job</Button>}</div>} />
      {p.loading && p.items.length === 0 ? <LoadingState label="Loading jobs" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
        p.items.length === 0 ? <EmptyState title="No training jobs" description="Register a dataset, then start a job. Results appear here only after a real run." /> : (
        <>
          <Table caption="Training jobs">
            <THead><Tr><Th>Name</Th><Th>State</Th><Th>Trainer</Th><Th>Created</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
            <TBody>{p.items.map((j) => (
              <Tr key={j.id}>
                <Td className="font-medium">{j.name}</Td>
                <Td><Badge tone={jobTone[j.state]}>{j.state}</Badge>{j.simulated && <span className="ml-1"><SimBadge /></span>}</Td>
                <Td>{j.trainer}</Td><Td className="whitespace-nowrap text-xs text-muted">{formatRelative(j.created_at)}</Td>
                <Td className="space-x-2 whitespace-nowrap"><Button size="sm" onClick={() => setSel(j)} aria-label={`Details for job ${j.name}`}>Details</Button>
                  {caps.run && (j.state === "queued" || j.state === "running") && <Button size="sm" variant="danger" loading={busy === j.id} onClick={() => void cancel(j)} aria-label={`Cancel job ${j.name}`}>Cancel</Button>}</Td>
              </Tr>))}</TBody>
          </Table>
          <LoadMore p={p} />
        </>
      )}
      {creating && <CreateJob onClose={() => setCreating(false)} onCreated={() => { setCreating(false); p.reload(); }} />}
      {sel && <JobDetail job={p.items.find((j) => j.id === sel.id) ?? sel} onClose={() => setSel(null)} />}
    </Card>
  );
}

function CreateJob({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const ds = useLoad((s) => selfApi.datasets({}, s), "datasets");
  const tr = useLoad((s) => selfApi.trainers(s), "trainers-create");
  const [name, setName] = useState("");
  const [dataset, setDataset] = useState("");
  const [trainer, setTrainer] = useState("");
  const [config, setConfig] = useState("{}");
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();
  let cfg: Record<string, unknown> | null = null;
  try { const v: unknown = JSON.parse(config); if (typeof v === "object" && v !== null && !Array.isArray(v)) cfg = v as Record<string, unknown>; } catch { /* invalid */ }
  const usable = (tr.data ?? []).filter((t) => t.availability === "available" || t.availability === "simulation");
  async function submit() {
    if (!cfg) return;
    setBusy(true); setErr(null);
    try { await selfApi.createJob({ name: name.trim(), dataset_id: dataset, trainer: trainer || undefined, config: cfg }); toast("Training job started.", "ok"); onCreated(); }
    catch (e) { setErr(toErr(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open onClose={onClose} title="New training job" description="Runs as a background task. Demonstration-scale trainer only."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!name.trim() || !dataset || !cfg} onClick={() => void submit()}>Start job</Button></>}>
      <div className="space-y-4">
        <Field label="Job name">{(f) => <Input {...f} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Select label="Dataset" value={dataset} onChange={setDataset} options={[["", ds.loading ? "Loading..." : (ds.data?.items.length ?? 0) === 0 ? "No datasets registered" : "Choose a dataset"], ...(ds.data?.items ?? []).map((d) => [d.id, d.name] as const)]} />
        {ds.error && <ErrBox error={ds.error} onRetry={ds.reload} />}
        <Select label="Trainer" value={trainer} onChange={setTrainer} options={[["", "Server default"], ...usable.map((t) => [t.name, `${t.name} (${label(t.availability)})`] as const)]} />
        <Field label="Config (JSON object)" error={cfg ? null : "Not a valid JSON object"}>{(f) => <Textarea {...f} className="font-mono text-xs" value={config} onChange={(e) => setConfig(e.target.value)} spellCheck={false} />}</Field>
        {err && <ErrBox error={err} title="Could not start job" />}
      </div>
    </Dialog>
  );
}

function JobDetail({ job, onClose }: { job: JobOut; onClose: () => void }) {
  const cp = useLoad((s) => selfApi.checkpoints(job.id, s), `cp:${job.id}:${job.state}`);
  return (
    <Dialog open onClose={onClose} title={job.name} footer={<Button onClick={onClose}>Close</Button>}>
      <div className="space-y-4">
        <p className="flex flex-wrap items-center gap-2"><Badge tone={jobTone[job.state]}>{job.state}</Badge>{job.simulated && <SimBadge />}<span className="text-xs text-muted">{job.trainer}, created {formatDateTime(job.created_at)}{job.finished_at ? `, finished ${formatDateTime(job.finished_at)}` : ""}</span></p>
        {job.error && <p role="alert" className="text-sm text-danger">{job.error}</p>}
        <section aria-label="Final metrics"><h3 className="text-sm font-semibold">Metrics</h3><Metrics data={job.metrics} empty="No metrics yet; they are recorded when the run finishes." /></section>
        {job.model_id && <p className="text-xs text-muted">Registered model version: <span className="font-mono">{job.model_id}</span></p>}
        <section aria-label="Checkpoints"><h3 className="text-sm font-semibold">Checkpoints</h3>
          {cp.loading && !cp.data ? <LoadingState label="Loading checkpoints" lines={1} /> : cp.error && !cp.data ? <ErrBox error={cp.error} onRetry={cp.reload} /> :
            !cp.data || cp.data.length === 0 ? <p className="mt-1 text-sm text-muted">No checkpoints saved.</p> : (
            <Table caption="Checkpoints"><THead><Tr><Th>Epoch</Th><Th>Metrics</Th><Th>SHA-256</Th></Tr></THead>
              <TBody>{cp.data.map((c) => <Tr key={c.id}><Td className="tabular-nums">{c.epoch}</Td><Td><Metrics data={c.metrics} /></Td><Td className={mono}>{c.sha256.slice(0, 16)}</Td></Tr>)}</TBody></Table>
          )}
        </section>
        <Json value={job.config} summary="Job config" />
      </div>
    </Dialog>
  );
}

function Models({ caps }: { caps: TrainCaps }) {
  const [stage, setStage] = useState("");
  const p = usePaged((c, s) => selfApi.models({ cursor: c, stage: stage || undefined }, s), `models:${stage}`);
  const [act, setAct] = useState<{ m: ModelVersionOut; kind: "stage" | "compare" | "rollback" } | null>(null);
  const [msg, setMsg] = useState<{ id: string; text: string; ok: boolean | null } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const { toast } = useToast();

  async function regression(m: ModelVersionOut) {
    setBusy(m.id);
    try {
      const r = await selfApi.regression(m.id);
      setMsg({ id: m.id, ok: r.passed, text: r.passed === null ? "Regression test inconclusive (no earlier version to compare)." : r.passed ? "Regression test passed." : "Regression test failed." });
      p.reload();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Model version registry" description="Registry pointers for models trained here. Promoting to active requires a bound approval and does not deploy anything."
        actions={<Select label="Stage" value={stage} onChange={setStage} options={[["", "All"], ...STAGES.map((s) => [s, s] as const)]} />} />
      {p.loading && p.items.length === 0 ? <LoadingState label="Loading models" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
        p.items.length === 0 ? <EmptyState title="No model versions" description="A successful training job registers a candidate version here." /> : (
        <>
          <Table caption="Model versions">
            <THead><Tr><Th>Model</Th><Th>Stage</Th><Th>Metrics</Th><Th>Regression</Th><Th>Created</Th><Th><span className="sr-only">Actions</span></Th></Tr></THead>
            <TBody>{p.items.map((m) => (
              <Tr key={m.id}>
                <Td><span className="font-medium">{m.name}</span> <span className="tabular-nums text-muted">v{m.version}</span><div className="text-xs text-muted">{m.trainer}</div></Td>
                <Td><Badge tone={m.stage === "active" ? "ok" : m.stage === "retired" ? "neutral" : "accent"}>{m.stage}</Badge></Td>
                <Td className="min-w-40"><Metrics data={m.metrics} /></Td>
                <Td className="text-xs">{m.regression ? <Json value={m.regression} summary="Result" /> : <span className="text-muted">not run</span>}{msg?.id === m.id && <p role="status" className={msg.ok === false ? "text-danger" : "text-muted"}>{msg.text}</p>}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{formatRelative(m.created_at)}</Td>
                <Td><div className="flex flex-wrap gap-1.5">
                  <Button size="sm" onClick={() => setAct({ m, kind: "compare" })} aria-label={`Compare ${m.name} v${m.version}`}>Compare</Button>
                  {caps.manage && <Button size="sm" loading={busy === m.id} onClick={() => void regression(m)} aria-label={`Regression test ${m.name} v${m.version}`}>Regression test</Button>}
                  {caps.manage && <Button size="sm" onClick={() => setAct({ m, kind: "stage" })} aria-label={`Change stage of ${m.name} v${m.version}`}>Stage</Button>}
                  {caps.manage && m.stage !== "active" && <Button size="sm" variant="danger" onClick={() => setAct({ m, kind: "rollback" })} aria-label={`Make ${m.name} v${m.version} active again`}>Restore</Button>}
                </div></Td>
              </Tr>))}</TBody>
          </Table>
          <LoadMore p={p} />
        </>
      )}
      {act?.kind === "compare" && <CompareDialog m={act.m} others={p.items} onClose={() => setAct(null)} />}
      {(act?.kind === "stage" || act?.kind === "rollback") && <StageDialog m={act.m} rollback={act.kind === "rollback"} onClose={() => setAct(null)} onDone={() => { setAct(null); p.reload(); }} />}
    </Card>
  );
}

function CompareDialog({ m, others, onClose }: { m: ModelVersionOut; others: ModelVersionOut[]; onClose: () => void }) {
  const [other, setOther] = useState("");
  const [res, setRes] = useState<Awaited<ReturnType<typeof selfApi.compareModels>> | null>(null);
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const choices = others.filter((o) => o.id !== m.id);
  async function go() {
    setBusy(true); setErr(null);
    try { setRes(await selfApi.compareModels(m.id, { other_id: other })); } catch (e) { setErr(toErr(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open onClose={onClose} title={`Compare ${m.name} v${m.version}`} footer={<Button onClick={onClose}>Close</Button>}>
      <div className="space-y-4">
        <Select label="Compare against" value={other} onChange={setOther} options={[["", "Choose a version"], ...choices.map((o) => [o.id, `${o.name} v${o.version} (${o.stage})`] as const)]} />
        <Button variant="primary" loading={busy} disabled={!other} onClick={() => void go()}>Compare</Button>
        {err && <ErrBox error={err} title="Comparison failed" />}
        {res && (
          <div className="space-y-2">
            {!res.comparable && <Badge tone="warm">not directly comparable</Badge>}
            <Table caption="Metric deltas"><THead><Tr><Th>Metric</Th><Th>This version</Th><Th>Other</Th><Th>Delta</Th></Tr></THead>
              <TBody>{Object.keys(res.deltas).map((k) => (
                <Tr key={k}><Td>{label(k)}</Td><Td className="tabular-nums">{String(res.metrics_a[k] ?? "n/a")}</Td><Td className="tabular-nums">{String(res.metrics_b[k] ?? "n/a")}</Td><Td className="tabular-nums">{res.deltas[k] === null ? "n/a" : String(res.deltas[k])}</Td></Tr>))}</TBody></Table>
            {res.notes.length > 0 && <ul className="list-disc pl-5 text-xs text-muted">{res.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
          </div>
        )}
      </div>
    </Dialog>
  );
}

function StageDialog({ m, rollback, onClose, onDone }: { m: ModelVersionOut; rollback: boolean; onClose: () => void; onDone: () => void }) {
  const [stage, setStage] = useState<ModelStage>(rollback ? "active" : m.stage);
  const [approvalId, setApprovalId] = useState("");
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();
  const needsApproval = stage === "active";
  async function go() {
    setBusy(true); setErr(null);
    try {
      const b = { stage, approval_id: approvalId || null };
      if (rollback) await selfApi.rollbackModel(m.id, b); else await selfApi.setStage(m.id, b);
      toast(rollback ? "Version restored as active." : `Stage set to ${stage}.`, "ok"); onDone();
    } catch (e) { setErr(toErr(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open onClose={onClose} title={rollback ? `Restore ${m.name} v${m.version}` : `Change stage of ${m.name} v${m.version}`}
      description={rollback ? "Makes this version the active registry pointer again. Needs a bound approval." : "Registry pointer only. Activating needs a bound approval."}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={(needsApproval && !approvalId) || (!rollback && stage === m.stage)} onClick={() => void go()}>{rollback ? "Restore" : "Set stage"}</Button></>}>
      <div className="space-y-4">
        {!rollback && <Select label="Stage" value={stage} onChange={(v) => setStage(v as ModelStage)} options={STAGES.map((s) => [s, s] as const)} />}
        {needsApproval && <Field label="Approval id">{(f) => <ApprovalPicker id={f.id} value={approvalId} onChange={setApprovalId} />}</Field>}
        {err && <ErrBox error={err} title="Could not change stage" />}
      </div>
    </Dialog>
  );
}
