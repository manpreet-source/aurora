"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useCursorList } from "@/lib/api/hooks/use-cursor-list";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { quantumApi, toErr } from "./api";
import { CircuitBuilder } from "./CircuitBuilder";
import { clbitsNeeded, PRESETS, validateCircuit } from "./logic";
import { ResultView } from "./ResultView";
import { ErrBox, Select, StateBadge } from "./shared";
import type { Availability, Circuit, QuantumCapabilitiesOut, QuantumJobOut } from "./types";

const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);
const EMPTY: Circuit = { num_qubits: 2, num_clbits: 0, ops: [] };

export function LabPanel({ caps, onSubmitted }: { caps: QuantumCapabilitiesOut | undefined; onSubmitted: () => void }) {
  const { toast } = useToast();
  const maxQ = caps?.max_qubits ?? 16;
  const [circuit, setCircuit] = useState<Circuit>(EMPTY);
  const [shots, setShots] = useState("1024");
  const [seed, setSeed] = useState("0");
  const [backend, setBackend] = useState("numpy_statevector");
  const [wantSv, setWantSv] = useState(false);
  const [busy, setBusy] = useState(false);
  const [submitErr, setSubmitErr] = useState<unknown>(null);
  const [job, setJob] = useState<QuantumJobOut | null>(null);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);

  const saved = useCursorList((cur, s) => quantumApi.circuits({ cursor: cur }, s), (c) => c.id, []);
  const live = usePolling((s) => quantumApi.job(job!.id, s), {
    deps: ["job", job?.id], intervalMs: 1500, enabled: !!job && !TERMINAL.has(job.state), stopWhen: (j) => TERMINAL.has(j.state),
  });
  const current = live.data && job && live.data.id === job.id ? live.data : job;

  const backends = Object.entries(caps?.backends ?? { numpy_statevector: "simulation" as Availability });
  const problems = validateCircuit(circuit, maxQ);
  const shotsN = Number(shots);
  const shotsOk = Number.isInteger(shotsN) && shotsN >= 0 && shotsN <= 1_000_000;
  const seedOk = Number.isInteger(Number(seed));
  const chosenAvail = backends.find(([k]) => k === backend)?.[1];
  const backendBlocked = chosenAvail === "unavailable" || chosenAvail === "not_configured";

  async function run() {
    setBusy(true);
    setSubmitErr(null);
    try {
      const j = await quantumApi.submit({ circuit: { ...circuit, num_clbits: Math.max(circuit.num_clbits, clbitsNeeded(circuit.ops)) }, shots: shotsN, seed: Number(seed), backend, return_statevector: wantSv });
      setJob(j);
      onSubmitted();
    } catch (e) { setSubmitErr(e); } finally { setBusy(false); }
  }
  async function save() {
    setSaving(true);
    try {
      await quantumApi.saveCircuit({ name: name.trim(), circuit });
      setName("");
      toast("Circuit saved.", "ok");
      await saved.reload();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setSaving(false); }
  }
  async function del(id: string) {
    try { await quantumApi.deleteCircuit(id); await saved.reload(); toast("Circuit deleted.", "ok"); } catch (e) { toast(toErr(e).message, "error"); }
  }
  async function cancel() {
    if (!current) return;
    try { setJob(await quantumApi.cancel(current.id)); onSubmitted(); } catch (e) { toast(toErr(e).message, "error"); }
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Card>
          <CardHeader title="Circuit builder" description="Gates are validated here and again by the server." actions={
            <div className="flex flex-wrap justify-end gap-1.5">
              {Object.entries(PRESETS).map(([k, p]) => <Button key={k} size="sm" onClick={() => setCircuit(p.circuit)}>{p.label}</Button>)}
              <Button size="sm" variant="ghost" onClick={() => setCircuit(EMPTY)}>Clear</Button>
            </div>
          } />
          <CircuitBuilder circuit={circuit} onChange={setCircuit} gates={caps?.gates} maxQubits={maxQ} disabled={busy} />
        </Card>

        <Card>
          <CardHeader title="Run simulation" description="Submits a seeded simulator job. Same circuit, shots and seed give the same result." />
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">Shots (0 = analytic only)
              <Input type="number" min={0} max={1000000} value={shots} aria-invalid={!shotsOk || undefined} onChange={(e) => setShots(e.target.value)} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">Seed
              <Input type="number" value={seed} aria-invalid={!seedOk || undefined} onChange={(e) => setSeed(e.target.value)} />
            </label>
            <Select label="Backend" value={backend} onChange={setBackend} options={backends.map(([k, a]) => [k, `${k} (${a.replace(/_/g, " ")})`] as const)} />
            <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" className="size-4 accent-accent" checked={wantSv} onChange={(e) => setWantSv(e.target.checked)} /> Statevector</label>
          </div>
          {problems.length > 0 && <ul className="mt-3 list-disc space-y-0.5 pl-5 text-xs text-warm" aria-label="Circuit problems">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
          {!shotsOk && <p role="alert" className="mt-2 text-xs text-danger">Shots must be a whole number from 0 to 1,000,000.</p>}
          {backendBlocked && <p role="alert" className="mt-2 text-xs text-danger">This backend is {chosenAvail?.replace(/_/g, " ")} and cannot run jobs here.</p>}
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button variant="primary" loading={busy} disabled={problems.length > 0 || !shotsOk || !seedOk || backendBlocked} onClick={() => void run()}>Run simulation</Button>
            {current && !TERMINAL.has(current.state) && <Button onClick={() => void cancel()}>Cancel job</Button>}
          </div>
          {submitErr != null && <div className="mt-4"><ErrBox error={submitErr} title="Job was not submitted" /></div>}
        </Card>

        {current && (
          <Card aria-live="polite">
            <CardHeader title="Result" actions={<StateBadge s={current.state} />} />
            <p className="mb-3 font-mono text-xs text-muted">job {current.id}</p>
            {(current.state === "queued" || current.state === "running") && <LoadingState label="Waiting for the simulator" lines={2} />}
            {current.state === "failed" && <ErrBox title="Job failed" error={new Error(current.error ?? "The simulator reported a failure without detail.")} />}
            {current.state === "cancelled" && <p className="text-sm text-muted">This job was cancelled before it produced a result.</p>}
            {current.state === "succeeded" && (current.result ? <ResultView result={current.result} /> : <p className="text-sm text-muted">The job succeeded but returned no result record.</p>)}
          </Card>
        )}
      </div>

      <Card className="h-fit">
        <CardHeader title="Saved circuits" description="Stored for your workspace." />
        <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); void save(); }} aria-label="Save circuit">
          <Input aria-label="Circuit name" placeholder="Circuit name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
          <Button type="submit" loading={saving} disabled={!name.trim() || circuit.ops.length === 0 || problems.length > 0}>Save</Button>
        </form>
        {saved.loading ? <LoadingState label="Loading saved circuits" lines={2} />
          : saved.error ? <ErrBox error={saved.error} onRetry={() => void saved.reload()} />
          : saved.items.length === 0 ? <EmptyState title="No saved circuits" description="Build a circuit and save it to keep it here." />
          : (
            <ul className="space-y-2">
              {saved.items.map((c) => (
                <li key={c.id} className="rounded-lg border border-line p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="min-w-0 truncate text-sm font-medium">{c.name}</span>
                    <Badge>{c.circuit.num_qubits}q / {c.circuit.ops.length} gates</Badge>
                  </div>
                  <div className="mt-2 flex gap-1.5">
                    <Button size="sm" onClick={() => setCircuit(c.circuit)} aria-label={`Load ${c.name}`}>Load</Button>
                    <Button size="sm" variant="danger" onClick={() => void del(c.id)} aria-label={`Delete ${c.name}`}>Delete</Button>
                  </div>
                </li>
              ))}
              {saved.hasMore && <li><Button size="sm" variant="ghost" loading={saved.loadingMore} onClick={() => void saved.loadMore()}>Load more</Button></li>}
            </ul>
          )}
      </Card>
    </div>
  );
}
