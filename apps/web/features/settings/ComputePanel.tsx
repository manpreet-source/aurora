"use client";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useApiQuery, usePolling } from "@/lib/api/hooks/use-polling";
import type { ComputeLimits, HardwareOut } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { Async, can, errMessage, READ_ONLY_NOTE, Stat, Toggle } from "./shared";

function Hardware({ h }: { h: HardwareOut }) {
  return (
    <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
      <Stat label="CPU" value={h.cpu_model} hint={`${h.cpu_physical ?? "?"} physical / ${h.cpu_logical} logical`} />
      <Stat label="Memory" value={`${(h.ram_total_mb / 1024).toFixed(1)} GB`} />
      <Stat label="Disk free" value={`${formatNumber(Math.round(h.disk_free_gb))} / ${formatNumber(Math.round(h.disk_total_gb))} GB`} />
      <Stat label="Platform" value={`${h.os} ${h.arch}`} />
      <Stat label="Accelerator" value={h.accelerator} hint={h.gpus.length ? h.gpus.map((g) => g.name).join(", ") : "No GPU detected"} />
      <Stat label="Python" value={h.python} />
    </dl>
  );
}

function Meter({ label, value }: { label: string; value: number }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <div>
      <div className="flex justify-between text-xs text-muted"><span>{label}</span><span className="tabular-nums">{v.toFixed(0)}%</span></div>
      <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(v)} className="mt-1 h-1.5 rounded-full bg-white/8">
        <div className="h-full rounded-full bg-accent" style={{ width: `${v}%` }} />
      </div>
    </div>
  );
}

function LimitsForm({ initial, canManage, onSaved }: { initial: ComputeLimits; canManage: boolean; onSaved: () => void }) {
  const { toast } = useToast();
  const [d, setD] = useState(initial);
  const [saving, setSaving] = useState(false);
  useEffect(() => setD(initial), [initial]);
  const dirty = JSON.stringify(d) !== JSON.stringify(initial);
  const err: Record<string, string> = {};
  if (!Number.isInteger(d.max_concurrent_tasks) || d.max_concurrent_tasks < 1) err.c = "A whole number of at least 1.";
  for (const k of ["max_cpu_percent", "max_ram_percent"] as const) if (!(d[k] > 0 && d[k] <= 100)) err[k] = "Between 1 and 100.";
  const num = (v: string) => (v.trim() === "" ? Number.NaN : Number(v));
  async function save() {
    setSaving(true);
    try {
      await api.compute.updateLimits(d);
      toast("Compute limits saved", "ok");
      onSaved();
    } catch (e) {
      toast(`Save failed: ${errMessage(e)}`, "error");
    } finally {
      setSaving(false);
    }
  }
  const dis = !canManage || saving;
  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="space-y-4">
      {!canManage && <p className="text-sm text-muted">{READ_ONLY_NOTE}</p>}
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Max concurrent tasks" error={err.c}>
          {(p) => <Input {...p} inputMode="numeric" value={Number.isNaN(d.max_concurrent_tasks) ? "" : d.max_concurrent_tasks} disabled={dis} onChange={(e) => setD({ ...d, max_concurrent_tasks: num(e.target.value) })} />}
        </Field>
        <Field label="Max CPU %" error={err.max_cpu_percent}>
          {(p) => <Input {...p} inputMode="numeric" value={Number.isNaN(d.max_cpu_percent) ? "" : d.max_cpu_percent} disabled={dis} onChange={(e) => setD({ ...d, max_cpu_percent: num(e.target.value) })} />}
        </Field>
        <Field label="Max RAM %" error={err.max_ram_percent}>
          {(p) => <Input {...p} inputMode="numeric" value={Number.isNaN(d.max_ram_percent) ? "" : d.max_ram_percent} disabled={dis} onChange={(e) => setD({ ...d, max_ram_percent: num(e.target.value) })} />}
        </Field>
      </div>
      <div className="divide-y divide-line rounded-lg border border-line px-4">
        <Toggle label="Cloud compute enabled" hint="No cloud executor exists in Phase 1; placement decisions report cloud as unavailable." checked={d.cloud_enabled} disabled={dis} onChange={(v) => setD({ ...d, cloud_enabled: v })} />
        <Toggle label="Cloud requires approval" checked={d.cloud_requires_approval} disabled={dis} onChange={(v) => setD({ ...d, cloud_requires_approval: v })} />
      </div>
      {canManage && (
        <div className="flex gap-2">
          <Button type="submit" variant="primary" loading={saving} disabled={!dirty || Object.keys(err).length > 0}>Save limits</Button>
          <Button disabled={!dirty || saving} onClick={() => setD(initial)}>Discard</Button>
        </div>
      )}
    </form>
  );
}

export function ComputePanel({ perms }: { perms: string[] }) {
  const hw = useApiQuery((s) => api.compute.hardware(s), []);
  const status = usePolling((s) => api.compute.status(s), { intervalMs: 5000 });
  const limits = useApiQuery((s) => api.compute.limits(s), []);
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Detected hardware" description="Read from this host at startup. Nothing is estimated." />
        <Async q={hw} label="Hardware">{(h) => <Hardware h={h} />}</Async>
      </Card>
      <Card>
        <CardHeader title="Live utilisation" description="Sampled every 5 s while this tab is visible." actions={status.data && <Badge tone={status.data.cloud_enabled ? "warm" : "ok"}>{status.data.cloud_enabled ? "cloud enabled" : "local only"}</Badge>} />
        <Async q={status} label="Utilisation">
          {(s) => (
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2"><Meter label="CPU" value={s.cpu_percent} /><Meter label="RAM" value={s.ram_percent} /></div>
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <Stat label="Active leases" value={formatNumber(s.active_leases)} />
                <Stat label="Queued" value={formatNumber(s.queued)} />
                <Stat label="RAM available" value={`${(s.ram_available_mb / 1024).toFixed(1)} GB`} />
                <Stat label="Load (1 m)" value={s.load_avg_1m == null ? "unavailable" : s.load_avg_1m.toFixed(2)} />
              </dl>
            </div>
          )}
        </Async>
      </Card>
      <Card>
        <CardHeader title="Limits" description="Only the concurrent-task cap is enforced (by the task runner). CPU and RAM caps currently affect only the advisory placement endpoint (/compute/decide)." />
        <Async q={limits} label="Limits">
          {(l) => <LimitsForm initial={l} canManage={can(perms, "compute:manage")} onSaved={() => void limits.refetch()} />}
        </Async>
      </Card>
    </div>
  );
}
