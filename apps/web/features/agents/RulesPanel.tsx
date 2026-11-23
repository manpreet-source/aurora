"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { agentsApi, toErr } from "./api";
import { ErrBox, Select } from "./shared";

export function RulesPanel() {
  const { toast } = useToast();
  const rules = usePolling((s) => agentsApi.rules(s), { deps: ["rules"] });
  const modes = usePolling((s) => agentsApi.modes(s), { deps: ["modes"] });
  const settings = usePolling((s) => agentsApi.collabSettings(s), { deps: ["collab-settings"] });
  const [mode, setMode] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cur = mode ?? settings.data?.default_mode ?? "";

  async function save() {
    setBusy(true);
    try { await agentsApi.setCollabSettings({ default_mode: cur }); toast("Default collaboration mode saved.", "ok"); setMode(null); await settings.refetch(); } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  const entries = Object.entries(rules.data?.rules ?? {}).sort(([a], [b]) => a.localeCompare(b));
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Delegation rules" description="Read-only view assembled from agent definitions. Edit an agent to change its rules." />
        {rules.loading && !rules.data ? <LoadingState label="Loading rules" lines={4} /> : !rules.data ? <ErrBox error={rules.error} onRetry={rules.refetch} /> : (
          <div className="space-y-3">
            {rules.data.cycles.length > 0 ? (
              <div role="alert" className="rounded-lg border border-danger/40 bg-danger/5 p-3 text-sm text-danger">Delegation cycles configured (agents in a cycle cannot be enabled): {rules.data.cycles.map((c) => c.join(" > ")).join("; ")}</div>
            ) : <p className="text-sm text-ok">No static delegation cycles.</p>}
            {entries.length === 0 ? <EmptyState title="No agents configured" /> : (
              <Table caption="Collaboration rules per agent">
                <THead><Tr><Th>Agent</Th><Th>May delegate to</Th><Th>May receive from</Th><Th>Max depth</Th><Th>Review on conflict</Th></Tr></THead>
                <TBody>{entries.map(([k, r]) => (
                  <Tr key={k}><Td className="font-mono text-xs">{k}</Td><Td>{r.may_delegate_to.length ? <span className="flex flex-wrap gap-1">{r.may_delegate_to.map((x) => <Badge key={x}>{x}</Badge>)}</span> : <span className="text-muted">nobody</span>}</Td><Td className="text-xs">{r.may_receive_from.join(", ") || "any that lists it"}</Td><Td>{r.max_delegation_depth}</Td><Td>{r.requires_review_on_conflict ? "yes" : "no"}</Td></Tr>
                ))}</TBody>
              </Table>
            )}
            <p className="text-xs text-muted">{rules.data.delegation_edges.length} configured delegation edge(s).</p>
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Human-AI collaboration mode" description="How much AI may do without a human. Security policy can only be tightened here, never loosened." />
        {settings.loading && !settings.data ? <LoadingState label="Loading settings" /> : !settings.data ? <ErrBox error={settings.error} onRetry={settings.refetch} /> : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-end gap-2">
              <Select label="Default mode" value={cur} onChange={setMode} options={(modes.data ?? []).map((m) => [m.mode, m.label] as const).concat(modes.data ? [] : [[cur, cur] as const])} />
              <Button variant="primary" loading={busy} disabled={mode === null || mode === settings.data.default_mode} onClick={save}>Save</Button>
            </div>
            {modes.data && <p className="text-xs text-muted">{modes.data.find((m) => m.mode === cur)?.description}</p>}
            {Object.keys(settings.data.per_domain).length > 0 && <p className="text-xs text-muted">Per-domain overrides: {Object.entries(settings.data.per_domain).map(([d, m]) => `${d}=${m}`).join(", ")}</p>}
          </div>
        )}
      </Card>
    </div>
  );
}
