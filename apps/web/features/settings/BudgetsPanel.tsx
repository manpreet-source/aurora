"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import type { BudgetCreate, BudgetOut, BudgetPeriod, BudgetScope } from "@/lib/api/types";
import { formatNumber, formatUsd } from "@/lib/format";
import { Async, can, errMessage } from "./shared";

const limitText = (used: string, max: string | null) => (max === null ? `${used} / no limit` : `${used} / ${max}`);

function Usage({ b }: { b: BudgetOut }) {
  const parts: string[] = [];
  if (b.max_tokens !== null || b.used_tokens) parts.push(`${limitText(formatNumber(b.used_tokens), b.max_tokens === null ? null : formatNumber(b.max_tokens))} tokens`);
  if (b.max_cost_usd !== null || b.used_cost_usd) parts.push(limitText(formatUsd(b.used_cost_usd), b.max_cost_usd === null ? null : formatUsd(b.max_cost_usd)));
  if (b.max_seconds !== null) parts.push(`${b.used_seconds.toFixed(0)} / ${b.max_seconds} s`);
  const ratios = [
    b.max_tokens ? b.used_tokens / b.max_tokens : 0,
    b.max_cost_usd ? b.used_cost_usd / b.max_cost_usd : 0,
    b.max_seconds ? b.used_seconds / b.max_seconds : 0,
  ];
  const r = Math.max(...ratios);
  return (
    <div className="min-w-40">
      <p className="text-xs tabular-nums text-muted">{parts.join(" · ") || "No usage"}</p>
      {r > 0 && (
        <div role="progressbar" aria-label="Budget used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round(r * 100))} className="mt-1 h-1 rounded-full bg-white/8">
          <div className={r >= 0.8 ? "h-full rounded-full bg-warm" : "h-full rounded-full bg-accent"} style={{ width: `${Math.min(100, r * 100)}%` }} />
        </div>
      )}
    </div>
  );
}

function CreateDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const { toast } = useToast();
  const [scope, setScope] = useState<BudgetScope>("tenant");
  const [period, setPeriod] = useState<BudgetPeriod>("day");
  const [tokens, setTokens] = useState("");
  const [cost, setCost] = useState("");
  const [hard, setHard] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const nonNeg = (v: string) => v.trim() === "" || (Number.isFinite(Number(v)) && Number(v) > 0);
  const valid = nonNeg(tokens) && nonNeg(cost) && (tokens.trim() !== "" || cost.trim() !== "");
  async function create() {
    const body: BudgetCreate = {
      scope: scope === "tenant" || scope === "user" ? scope : "tenant",
      period,
      max_tokens: tokens.trim() === "" ? null : Math.floor(Number(tokens)),
      max_cost_usd: cost.trim() === "" ? null : Number(cost),
      hard_limit: hard,
    };
    setBusy(true);
    setErr(null);
    try {
      await api.budgets.create(body);
      toast("Budget created", "ok");
      setTokens(""); setCost("");
      onCreated();
      onClose();
    } catch (e) {
      setErr(errMessage(e));
    } finally {
      setBusy(false);
    }
  }
  const sel = "h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";
  return (
    <Dialog open={open} onClose={onClose} title="New budget" description="Set a token and/or cost ceiling. Hard limits block requests; soft limits warn."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!valid} onClick={() => void create()}>Create</Button></>}>
      <div className="space-y-3">
        <Field label="Scope" hint="Per-task and per-conversation budgets are created by those features, not here.">
          {(p) => <select {...p} className={sel} value={scope} onChange={(e) => setScope(e.target.value as BudgetScope)}><option value="tenant">Whole workspace</option></select>}
        </Field>
        <Field label="Period">
          {(p) => <select {...p} className={sel} value={period} onChange={(e) => setPeriod(e.target.value as BudgetPeriod)}><option value="day">Day</option><option value="month">Month</option><option value="lifetime">Lifetime</option></select>}
        </Field>
        <Field label="Max tokens" error={nonNeg(tokens) ? null : "Must be a positive number."}>
          {(p) => <Input {...p} inputMode="numeric" placeholder="No limit" value={tokens} onChange={(e) => setTokens(e.target.value)} />}
        </Field>
        <Field label="Max cost (USD)" error={nonNeg(cost) ? null : "Must be a positive number."} hint={!valid && tokens.trim() === "" && cost.trim() === "" ? "Set at least one limit." : undefined}>
          {(p) => <Input {...p} inputMode="decimal" placeholder="No limit" value={cost} onChange={(e) => setCost(e.target.value)} />}
        </Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-accent" checked={hard} onChange={(e) => setHard(e.target.checked)} /> Hard limit (block when exceeded)</label>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      </div>
    </Dialog>
  );
}

export function BudgetsPanel({ perms }: { perms: string[] }) {
  const { toast } = useToast();
  const q = useApiQuery((s) => api.budgets.list(s), []);
  const canManage = can(perms, "budgets:manage");
  const [creating, setCreating] = useState(false);
  const [del, setDel] = useState<BudgetOut | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function run(id: string, fn: () => Promise<unknown>, ok: string) {
    setBusyId(id);
    try {
      await fn();
      toast(ok, "ok");
      await q.refetch();
    } catch (e) {
      toast(errMessage(e), "error");
    } finally {
      setBusyId(null);
    }
  }
  return (
    <Card>
      <CardHeader title="Budgets" description="Usage is accounted by the model gateway; figures are real, not projected."
        actions={canManage && <Button size="sm" variant="primary" onClick={() => setCreating(true)}>New budget</Button>} />
      <Async q={q} label="Budgets">
        {(items) => items.length === 0 ? (
          <EmptyState title="No budgets set" description="Without a budget, usage is recorded but not limited." />
        ) : (
          <Table caption="Budgets">
            <THead><Tr><Th>Scope</Th><Th>Period</Th><Th>Usage</Th><Th>Mode</Th>{canManage && <Th><span className="sr-only">Actions</span></Th>}</Tr></THead>
            <TBody>
              {items.map((b) => (
                <Tr key={b.id}>
                  <Td className="capitalize">{b.scope}{b.scope_id ? <span className="ml-1 font-mono text-xs text-muted">{b.scope_id.slice(0, 8)}</span> : null}</Td>
                  <Td className="capitalize">{b.period}</Td>
                  <Td><Usage b={b} /></Td>
                  <Td><Badge tone={!b.enabled ? "neutral" : b.hard_limit ? "warm" : "accent"}>{!b.enabled ? "disabled" : b.hard_limit ? "hard" : "soft"}</Badge></Td>
                  {canManage && (
                    <Td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="ghost" disabled={busyId === b.id} onClick={() => void run(b.id, () => api.budgets.update(b.id, { enabled: !b.enabled }), b.enabled ? "Budget disabled" : "Budget enabled")}>{b.enabled ? "Disable" : "Enable"}</Button>
                      <Button size="sm" variant="ghost" disabled={busyId === b.id} onClick={() => void run(b.id, () => api.budgets.update(b.id, { hard_limit: !b.hard_limit }), "Budget mode changed")}>{b.hard_limit ? "Make soft" : "Make hard"}</Button>
                      <Button size="sm" variant="danger" disabled={busyId === b.id} onClick={() => setDel(b)}>Delete</Button>
                    </Td>
                  )}
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Async>
      <CreateDialog open={creating} onClose={() => setCreating(false)} onCreated={() => void q.refetch()} />
      <Dialog open={del !== null} onClose={() => setDel(null)} title="Delete budget?" description="Requests will no longer be limited by it. Recorded usage is kept."
        footer={<><Button onClick={() => setDel(null)}>Cancel</Button><Button variant="danger" onClick={() => { const b = del; setDel(null); if (b) void run(b.id, () => api.budgets.delete(b.id), "Budget deleted"); }}>Delete</Button></>} />
    </Card>
  );
}
