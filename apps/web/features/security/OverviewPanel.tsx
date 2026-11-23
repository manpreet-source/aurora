"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { Field, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { StopScope } from "@/lib/api/types";
import { securityApi, toErr, useLoad } from "./api";
import { ErrBox, Select } from "./shared";

const scopes: ReadonlyArray<readonly [string, string]> = [
  ["all", "All (generation, task starts, tools)"], ["tasks", "Tasks only"], ["generation", "Generation only"],
];

function Stat({ label, value, tone }: { label: string; value: number; tone?: "warm" | "danger" }) {
  return (
    <div className="rounded-lg border border-line p-4">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`mt-1 text-2xl font-semibold tabular-nums ${tone === "danger" ? "text-danger" : tone === "warm" ? "text-warm" : "text-text"}`}>{formatNumber(value)}</dd>
    </div>
  );
}

export function OverviewPanel({ canStop, onChanged }: { canStop: boolean; onChanged: () => void }) {
  const ov = useLoad((s) => securityApi.overview(s), "overview");
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<StopScope>("all");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  if (ov.loading && !ov.data) return <LoadingState label="Loading security overview" lines={4} />;
  if (ov.error && !ov.data) return <ErrBox error={ov.error} onRetry={ov.reload} />;
  const d = ov.data;
  if (!d) return null;
  const stop = d.stop;

  async function engage() {
    setBusy(true);
    try {
      await securityApi.engage({ scope, reason: reason.trim() });
      toast("STOP engaged.", "ok");
      setOpen(false); setReason(""); ov.reload(); onChanged();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  async function release() {
    setBusy(true);
    try {
      await securityApi.release();
      toast("STOP released.", "ok");
      ov.reload(); onChanged();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-4">
      <Card className={stop.active ? "border-danger/50" : undefined}>
        <CardHeader
          title="STOP switch"
          description="Tenant-wide emergency halt. Checked before every generation, task start and between task steps."
          actions={<Badge tone={stop.active ? "danger" : "ok"}>{stop.active ? "engaged" : "released"}</Badge>}
        />
        {stop.active ? (
          <p className="text-sm text-muted">
            Scope <span className="text-text">{stop.scope}</span>. Reason: <span className="text-text">{stop.reason ?? "none given"}</span>.
            Engaged {formatDateTime(stop.engaged_at)}.
          </p>
        ) : (
          <p className="text-sm text-muted">Not engaged. Generation and tasks run normally, subject to policy and budgets.</p>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-3">
          {stop.active
            ? <Button onClick={release} loading={busy} disabled={!canStop}>Release STOP</Button>
            : <Button variant="danger" onClick={() => setOpen(true)} disabled={!canStop}>Engage STOP</Button>}
          {!canStop && <span className="text-xs text-muted">Requires the security:stop permission.</span>}
        </div>
      </Card>

      <Card>
        <CardHeader title="Last 24 hours" description="Counts come from recorded scanner findings, approvals and policies." />
        <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Pending approvals" value={d.pending_approvals} tone={d.pending_approvals > 0 ? "warm" : undefined} />
          <Stat label="Scanner findings" value={d.findings_24h} />
          <Stat label="Blocked inputs" value={d.blocked_24h} tone={d.blocked_24h > 0 ? "danger" : undefined} />
          <Stat label="Policies enabled" value={d.policies_enabled} />
        </dl>
        <h3 className="mt-5 text-xs font-medium text-muted">Findings by risk level</h3>
        {Object.keys(d.risk_counts_24h).length === 0 ? (
          <p className="mt-1 text-sm text-muted">No findings recorded in the last 24 hours.</p>
        ) : (
          <ul className="mt-2 flex flex-wrap gap-2">
            {Object.entries(d.risk_counts_24h).map(([k, v]) => <li key={k}><Badge>{k}: {formatNumber(v)}</Badge></li>)}
          </ul>
        )}
      </Card>

      <Dialog
        open={open} onClose={() => setOpen(false)} title="Engage STOP"
        description="This halts work for everyone in the tenant until released. The reason is written to the audit log."
        footer={<>
          <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="danger" onClick={engage} loading={busy} disabled={reason.trim().length < 3}>Engage STOP</Button>
        </>}
      >
        <div className="space-y-3">
          <Select label="Scope" value={scope} onChange={(v) => setScope(v as StopScope)} options={scopes} />
          <Field label="Reason (3-500 characters)">
            {(p) => <Textarea {...p} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />}
          </Field>
        </div>
      </Dialog>
    </div>
  );
}
