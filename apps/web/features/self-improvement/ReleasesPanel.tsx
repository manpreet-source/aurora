"use client";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime, formatRelative } from "@/lib/format";
import { selfApi, toErr, useLoad, usePaged, type ErrInfo, type ReleaseOut } from "./api";
import type { Caps } from "./ProposalsPanel";
import { ApprovalPicker, ErrBox, Json, LoadingState, LoadMore, label, Metrics, mono, ReleaseBadge, Select } from "./shared";

const STATUSES = [["", "All statuses"], ["pending_approval", "Pending approval"], ["staged", "Staged"], ["active", "Active"], ["monitoring", "Monitoring"], ["completed", "Completed"], ["rolled_back", "Rolled back"], ["failed", "Failed"]] as const;
const LIVE = new Set(["staged", "active", "monitoring"]);

export function ReleasesPanel({ caps, draft, clearDraft }: { caps: Caps; draft: { proposalId: string; approvalId: string | null } | null; clearDraft: () => void }) {
  const [status, setStatus] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const p = usePaged((c, s) => selfApi.releases({ cursor: c, status: status || undefined }, s), `rel:${status}`);
  const cfg = useLoad((s) => selfApi.config(s), "config");
  useEffect(() => { if (draft) setCreating(true); }, [draft]);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Deployment history"
          description="Staged, config-level releases of approved prompt, config and routing candidates. Every release keeps the previous version for rollback. Nothing here modifies code."
          actions={<div className="flex items-end gap-2"><Select label="Status" value={status} onChange={setStatus} options={STATUSES} />{caps.release && <Button variant="primary" onClick={() => setCreating(true)}>New release</Button>}</div>}
        />
        {p.loading && p.items.length === 0 ? <LoadingState label="Loading releases" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
          p.items.length === 0 ? <EmptyState title="No releases" description="Approved prompt, config or routing proposals can be released here, in stages, with automatic regression monitoring." /> : (
          <>
            <Table caption="Releases">
              <THead><Tr><Th>Target</Th><Th>Status</Th><Th>Stage</Th><Th>Config version</Th><Th>Updated</Th><Th><span className="sr-only">Open</span></Th></Tr></THead>
              <TBody>
                {p.items.map((r) => (
                  <Tr key={r.id}>
                    <Td><div>{label(r.target)}</div><div className="font-mono text-xs text-muted">{r.target_key}</div></Td>
                    <Td><ReleaseBadge s={r.status} />{r.auto_rolled_back && <Badge className="ml-1" tone="warm">auto rollback</Badge>}</Td>
                    <Td className="tabular-nums">{r.stages[r.current_stage_index] ?? "n/a"}% <span className="text-xs text-muted">({r.current_stage_index + 1}/{r.stages.length})</span></Td>
                    <Td className="tabular-nums">v{r.config_version}{r.previous_version !== null && <span className="text-xs text-muted"> from v{r.previous_version}</span>}</Td>
                    <Td className="whitespace-nowrap text-xs text-muted">{formatRelative(r.updated_at)}</Td>
                    <Td><Button size="sm" onClick={() => setSel(r.id)} aria-label={`Open release ${r.target_key}`}>Open</Button></Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
            <LoadMore p={p} />
          </>
        )}
      </Card>

      <Card>
        <CardHeader title="Active configuration versions" description="What the system is running now, per target." />
        {cfg.loading && !cfg.data ? <LoadingState label="Loading config" lines={2} /> : cfg.error && !cfg.data ? <ErrBox error={cfg.error} onRetry={cfg.reload} /> :
          !cfg.data || cfg.data.length === 0 ? <EmptyState title="No released configuration" description="No release has changed any configuration; defaults are in effect." /> : (
          <Table caption="Active config versions">
            <THead><Tr><Th>Target</Th><Th>Version</Th><Th>Since</Th><Th>Value</Th></Tr></THead>
            <TBody>{cfg.data.map((c) => (
              <Tr key={`${c.target}:${c.target_key}:${c.version}`}>
                <Td><div>{label(c.target)}</div><div className="font-mono text-xs text-muted">{c.target_key}</div></Td>
                <Td className="tabular-nums">v{c.version}</Td><Td className="text-xs text-muted">{formatDateTime(c.created_at)}</Td>
                <Td><Json value={c.value} summary="Value" /></Td>
              </Tr>))}</TBody>
          </Table>
        )}
      </Card>

      {creating && <CreateRelease caps={caps} draft={draft} onClose={() => { setCreating(false); clearDraft(); }} onCreated={(r) => { setCreating(false); clearDraft(); setSel(r.id); p.reload(); }} />}
      {sel && <ReleaseDialog id={sel} release={p.items.find((r) => r.id === sel) ?? null} caps={caps} onClose={() => setSel(null)} onChanged={p.reload} />}
    </div>
  );
}

function CreateRelease({ draft, onClose, onCreated }: { caps: Caps; draft: { proposalId: string; approvalId: string | null } | null; onClose: () => void; onCreated: (r: ReleaseOut) => void }) {
  const [proposalId, setProposalId] = useState(draft?.proposalId ?? "");
  const [approvalId, setApprovalId] = useState(draft?.approvalId ?? "");
  const [stages, setStages] = useState("10,50,100");
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const { toast } = useToast();
  const list = stages.split(",").map((s) => Number(s.trim()));
  const stagesOk = list.length > 0 && list.every((n, i) => Number.isInteger(n) && n >= 1 && n <= 100 && (i === 0 || n > list[i - 1]!)) && list[list.length - 1] === 100;

  async function submit() {
    setBusy(true); setErr(null);
    try { const r = await selfApi.createRelease({ proposal_id: proposalId, approval_id: approvalId, stages: list }); toast("Release staged.", "ok"); onCreated(r); }
    catch (e) { setErr(toErr(e)); } finally { setBusy(false); }
  }
  return (
    <Dialog open onClose={onClose} title="Start staged release" description="Only approved prompt, config or routing proposals. The approval must be decided, unconsumed and bound to this exact change."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!proposalId || !approvalId || !stagesOk} onClick={() => void submit()}>Start release</Button></>}>
      <div className="space-y-4">
        <Field label="Proposal id">{(f) => <Input {...f} className="font-mono text-xs" value={proposalId} onChange={(e) => setProposalId(e.target.value.trim())} />}</Field>
        <Field label="Approval id">{(f) => <ApprovalPicker id={f.id} value={approvalId} onChange={setApprovalId} />}</Field>
        <Field label="Traffic stages (percent, ascending, ending at 100)" error={stagesOk ? null : "e.g. 10,50,100"}>{(f) => <Input {...f} value={stages} onChange={(e) => setStages(e.target.value)} />}</Field>
        {err && <ErrBox error={err} title="Could not start release" />}
      </div>
    </Dialog>
  );
}

function ReleaseDialog({ id, release, caps, onClose, onChanged }: { id: string; release: ReleaseOut | null; caps: Caps; onClose: () => void; onChanged: () => void }) {
  const rel = useLoad((s) => selfApi.release(id, s), `release:${id}:${release?.updated_at ?? ""}`);
  const mon = useLoad((s) => selfApi.monitor(id, s), `monitor:${id}`);
  const ev = useLoad((s) => selfApi.events(id, s), `events:${id}`);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [rolling, setRolling] = useState(false);
  const { toast } = useToast();
  const r = rel.data ?? release;
  const reloadAll = () => { rel.reload(); mon.reload(); ev.reload(); onChanged(); };

  async function run(key: string, fn: () => Promise<unknown>, ok: string) {
    setBusy(key); setErr(null);
    try { await fn(); toast(ok, "ok"); reloadAll(); } catch (e) { setErr(toErr(e)); } finally { setBusy(null); }
  }
  const live = !!r && LIVE.has(r.status);
  const m = mon.data;
  const keys = m ? Array.from(new Set([...Object.keys(m.baseline_metrics), ...Object.keys(m.current_metrics)])) : [];

  return (
    <Dialog open onClose={onClose} title={r ? `Release ${r.target_key}` : "Release"} footer={<Button onClick={onClose}>Close</Button>}>
      {!r ? (rel.error ? <ErrBox error={rel.error} onRetry={rel.reload} /> : <LoadingState label="Loading release" />) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2"><ReleaseBadge s={r.status} />{r.auto_rolled_back && <Badge tone="warm">auto rollback</Badge>}
            <span className="text-sm tabular-nums">{r.stages[r.current_stage_index] ?? "n/a"}% of traffic (stage {r.current_stage_index + 1} of {r.stages.length}: {r.stages.join(" / ")})</span></div>
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            <div><dt className="text-xs text-muted">Target</dt><dd>{label(r.target)}</dd></div>
            <div><dt className="text-xs text-muted">Config version</dt><dd className="tabular-nums">v{r.config_version}{r.previous_version !== null ? ` (rollback target v${r.previous_version})` : " (no previous version)"}</dd></div>
            <div><dt className="text-xs text-muted">Proposal</dt><dd className={mono}>{r.proposal_id}</dd></div>
            <div><dt className="text-xs text-muted">Approved by</dt><dd className={mono}>{r.approved_by}</dd></div>
            {r.rollback_reason && <div className="sm:col-span-2"><dt className="text-xs text-muted">Rollback reason</dt><dd className="text-warm">{r.rollback_reason}</dd></div>}
          </dl>
          <Json value={r.change} summary="Released change" />

          <section aria-label="Monitoring"><h3 className="text-sm font-semibold">Monitoring</h3>
            {mon.loading && !m ? <LoadingState label="Loading monitor" lines={2} /> : mon.error && !m ? <ErrBox error={mon.error} onRetry={mon.reload} title="Monitoring unavailable" /> : m && (
              <div className="mt-2 space-y-2">
                <p className="text-sm">
                  {m.regression_detected === null ? <Badge tone="neutral">insufficient data</Badge> : m.regression_detected ? <Badge tone="danger">regression detected</Badge> : <Badge tone="ok">no regression</Badge>}
                  <span className="ml-2 text-xs text-muted">{m.samples} samples, recommendation: {label(m.recommendation)}</span>
                </p>
                {keys.length > 0 ? (
                  <Table caption="Release metrics before and after">
                    <THead><Tr><Th>Metric</Th><Th>Before</Th><Th>Now</Th><Th>Threshold</Th></Tr></THead>
                    <TBody>{keys.map((k) => <Tr key={k}><Td>{label(k)}</Td><Td className="tabular-nums">{m.baseline_metrics[k] ?? "n/a"}</Td><Td className="tabular-nums">{m.current_metrics[k] ?? "n/a"}</Td><Td className="tabular-nums">{m.thresholds[k] ?? "n/a"}</Td></Tr>)}</TBody>
                  </Table>
                ) : <Metrics data={null} empty="No metrics collected yet." />}
              </div>
            )}
          </section>

          {err && <ErrBox error={err} title="Action failed" />}
          {live && (
            <div className="flex flex-wrap gap-2 border-t border-line pt-4">
              {caps.release && <Button loading={busy === "adv"} onClick={() => void run("adv", () => selfApi.advanceRelease(id, {}), "Advanced to the next stage.")}>Advance stage</Button>}
              {caps.release && <Button loading={busy === "chk"} onClick={() => void run("chk", () => selfApi.check(id), "Regression check finished.")}>Run regression check</Button>}
              {caps.rollback && <Button variant="danger" onClick={() => setRolling(true)}>Roll back...</Button>}
            </div>
          )}
          {rolling && (
            <form className="space-y-2 rounded-lg border border-danger/30 p-3" onSubmit={(e) => { e.preventDefault(); void run("rb", async () => { await selfApi.rollbackRelease(id, { reason: reason.trim() }); setRolling(false); }, "Rolled back to the previous version."); }}>
              <Field label="Rollback reason (min 3 characters)">{(f) => <Input {...f} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
              <div className="flex gap-2"><Button type="submit" variant="danger" loading={busy === "rb"} disabled={reason.trim().length < 3}>Confirm rollback</Button><Button onClick={() => setRolling(false)}>Cancel</Button></div>
            </form>
          )}

          <section aria-label="Events"><h3 className="text-sm font-semibold">Deployment events</h3>
            {ev.loading && !ev.data ? <LoadingState label="Loading events" lines={2} /> : ev.error && !ev.data ? <ErrBox error={ev.error} onRetry={ev.reload} /> :
              !ev.data || ev.data.length === 0 ? <p className="mt-1 text-sm text-muted">No events recorded.</p> : (
              <ol className="mt-2 space-y-2">{ev.data.map((e) => (
                <li key={e.id} className="rounded-md border border-line px-3 py-2 text-xs"><span className="font-medium text-text">{label(e.event)}</span> <span className="text-muted">{formatDateTime(e.created_at)}{e.actor_id ? ` by ${e.actor_id}` : " (system)"}</span>
                  {Object.keys(e.detail).length > 0 && <Json value={e.detail} summary="Detail" />}</li>))}</ol>
            )}
          </section>
        </div>
      )}
    </Dialog>
  );
}
