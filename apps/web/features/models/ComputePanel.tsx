"use client";
import { useState } from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import type { ProviderOut } from "@/lib/api/types";
import { errInfo, useResource, type ErrInfo, type Resource } from "./api";
import { availTone, extApi, type Placement } from "./ext-api";
import { ErrBox, SelectField } from "./shared";

const looksVllm = (p: ProviderOut) => /vllm/i.test(`${p.name} ${p.base_url ?? ""} ${JSON.stringify(p.config)}`);

function Stat({ label, value }: { label: string; value: string }) {
  return <div><dt className="text-xs text-muted">{label}</dt><dd className="text-sm font-medium tabular-nums">{value}</dd></div>;
}

function Placement_() {
  const [kind, setKind] = useState("model.inference");
  const [gpu, setGpu] = useState("false");
  const [sens, setSens] = useState("internal");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [out, setOut] = useState<Placement | null>(null);
  async function run(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null);
    try { setOut(await extApi.decide({ kind, needs_gpu: gpu === "true", data_sensitivity: sens })); } catch (x) { setErr(errInfo(x)); setOut(null); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Where would a workload run?" description="Asks the placement policy. Nothing is started." />
      <form onSubmit={run} className="grid gap-3 sm:grid-cols-4 sm:items-end">
        <Field label="Workload">{(p) => <SelectField {...p} value={kind} onChange={(e) => setKind(e.target.value)}><option value="model.inference">Model inference</option><option value="embedding.batch">Embedding batch</option><option value="training.run">Training job</option></SelectField>}</Field>
        <Field label="Needs GPU">{(p) => <SelectField {...p} value={gpu} onChange={(e) => setGpu(e.target.value)}><option value="false">No</option><option value="true">Yes</option></SelectField>}</Field>
        <Field label="Data sensitivity">{(p) => <SelectField {...p} value={sens} onChange={(e) => setSens(e.target.value)}><option value="public">Public</option><option value="internal">Internal</option><option value="confidential">Confidential</option></SelectField>}</Field>
        <Button type="submit" loading={busy}>Decide</Button>
      </form>
      <div aria-live="polite" className="mt-3 text-sm">
        {err && <ErrBox error={err} title="Decision failed" />}
        {out && <p className="flex flex-wrap items-center gap-2"><Badge tone={out.target === "deny" ? "danger" : out.target === "cloud" ? "warm" : "ok"}>{out.target}</Badge><span>{out.reason}</span>{out.requires_approval && <Badge tone="warm">approval required</Badge>}<Badge tone={out.cloud_available ? "ok" : "neutral"}>{out.cloud_available ? "cloud executor available" : "no cloud executor"}</Badge></p>}
      </div>
    </Card>
  );
}

export function ComputePanel({ providers }: { providers: Resource<ProviderOut[]> }) {
  const hw = useResource((s) => extApi.hardware(s));
  const st = useResource((s) => extApi.computeStatus(s));
  const gpu = useResource((s) => extApi.gpu(s));
  const trainers = useResource((s) => extApi.trainers(s));
  const jobs = useResource((s) => extApi.jobs(s));
  const vllm = (providers.data ?? []).filter(looksVllm);
  const refresh = () => { hw.reload(); st.reload(); gpu.reload(); trainers.reload(); jobs.reload(); };

  return (
    <div className="space-y-6">
      <div className="flex justify-end"><Button size="sm" variant="ghost" onClick={refresh}>Refresh all</Button></div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Local hardware" description="Detected on the machine running the backend." />
          {hw.loading && !hw.data ? <LoadingState label="Detecting hardware" lines={2} /> : hw.error ? <ErrBox error={hw.error} onRetry={hw.reload} /> : hw.data && (
            <dl className="grid grid-cols-2 gap-3">
              <Stat label="CPU" value={`${hw.data.cpu_model} (${hw.data.cpu_logical} logical)`} />
              <Stat label="Memory" value={`${Math.round(hw.data.ram_total_mb / 1024)} GB`} />
              <Stat label="Disk free" value={`${hw.data.disk_free_gb} of ${hw.data.disk_total_gb} GB`} />
              <Stat label="Accelerator" value={hw.data.accelerator === "none" ? "none detected" : hw.data.accelerator} />
              {hw.data.gpus.map((g, i) => <Stat key={i} label={`GPU (${g.backend})`} value={`${g.name}${g.memory_mb ? ` · ${Math.round(g.memory_mb / 1024)} GB` : ""}`} />)}
            </dl>
          )}
          {st.data && <p className="mt-4 text-xs text-muted">Now: CPU {st.data.cpu_percent.toFixed(0)}%, RAM {st.data.ram_percent.toFixed(0)}%, {st.data.active_leases} active lease(s), {st.data.queued} queued. Cloud {st.data.cloud_enabled ? "enabled" : "disabled"}.</p>}
          {st.error && <p className="mt-4 text-xs text-danger">Live status failed: {st.error.message}</p>}
        </Card>

        <Card>
          <CardHeader title="GPU availability" description="NVIDIA metrics only; Apple Metal has no metrics source here." />
          {gpu.loading && !gpu.data ? <LoadingState label="Querying GPU" lines={1} /> : gpu.error ? <ErrBox error={gpu.error} onRetry={gpu.reload} /> : gpu.data && (
            <div className="text-sm">
              <p className="flex flex-wrap items-center gap-2"><Badge tone={availTone(gpu.data.availability)}>{gpu.data.availability.replace("_", " ")}</Badge><span className="text-muted">{gpu.data.detail}</span></p>
              {gpu.data.devices.length > 0 && <ul className="mt-3 space-y-1">{gpu.data.devices.map((d) => <li key={d.index}>{d.name}: {d.memory_used_mb ?? "?"} / {d.memory_total_mb ?? "?"} MB, {d.utilization_percent ?? "?"}% utilised</li>)}</ul>}
            </div>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader title="Executors and trainers" description="The local executor is the only one that runs. GPU trainers report their real availability." />
        {trainers.loading && !trainers.data ? <LoadingState label="Loading trainers" lines={2} /> : trainers.error ? <ErrBox error={trainers.error} onRetry={trainers.reload} /> :
          (trainers.data ?? []).length === 0 ? <p className="text-sm text-muted">No trainer plugins are registered.</p> : (
            <ul className="divide-y divide-line text-sm">
              {trainers.data!.map((t) => (
                <li key={t.name} className="py-2"><div className="flex flex-wrap items-center gap-2"><span className="font-medium">{t.name}</span><Badge tone={availTone(t.availability)}>{t.availability.replace("_", " ")}</Badge>{t.requires_gpu && <Badge>needs GPU</Badge>}</div><p className="text-xs text-muted">{t.description}{t.detail ? ` ${t.detail}` : ""}</p></li>
              ))}
            </ul>
          )}
        <div className="mt-4 border-t border-line pt-3 text-sm">
          <h3 className="mb-1 font-medium">Recent training jobs</h3>
          {jobs.error ? <p className="text-xs text-muted">Could not load jobs: {jobs.error.message}</p> : (jobs.data?.items.length ?? 0) === 0 ? <p className="text-xs text-muted">No training jobs yet.</p> : (
            <ul className="space-y-0.5 text-xs">{jobs.data!.items.map((j) => <li key={j.id}>{j.name ?? j.trainer ?? j.id.slice(0, 8)} <Badge>{j.state ?? j.status ?? "unknown"}</Badge></li>)}</ul>
          )}
          <Link href="/self-improvement" className="mt-2 inline-block text-accent hover:underline">Open training and self-improvement</Link>
        </div>
      </Card>

      <Placement_ />

      <Card>
        <CardHeader title="vLLM and local inference servers" description="Isolation guidance for self-hosted OpenAI-compatible servers." />
        {vllm.length > 0
          ? <p className="mb-2 text-sm">Providers that look like vLLM: {vllm.map((p) => <Badge key={p.id} className="mr-1">{p.name} ({p.status})</Badge>)}</p>
          : <p className="mb-2 text-sm text-muted">No provider looks like vLLM. A vLLM server is not detected or assumed.</p>}
        <ul className="list-disc space-y-1 pl-5 text-sm text-warm">
          <li>Run vLLM in its own container or process, not inside the Aurora backend.</li>
          <li>Bind it to loopback or a private network; it has no authentication of its own by default.</li>
          <li>Do not enable remote-code loading for models you have not reviewed.</li>
          <li>Needs a supported GPU; this host reports its accelerator above.</li>
        </ul>
      </Card>
    </div>
  );
}
