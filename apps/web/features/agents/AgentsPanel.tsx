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
import { agentsApi, toErr } from "./api";
import { AgentDetail } from "./AgentDetail";
import { CreateAgentDialog } from "./CreateAgentDialog";
import { ErrBox, Select, StatusBadge } from "./shared";

export function AgentsPanel() {
  const { toast } = useToast();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const list = useCursorList((cursor, s) => agentsApi.list({ cursor, status: status || undefined, q: q || undefined }, s), (a) => a.id, [status, q]);
  const roster = usePolling((s) => agentsApi.roster(s), { deps: ["roster"] });
  const unseeded = roster.data?.filter((r) => !r.seeded).length ?? 0;

  async function seed() {
    setSeeding(true);
    try {
      const r = await agentsApi.seed();
      toast(`Roster seeded: ${r.created.length} created, ${r.existing.length} already present.`, "ok");
      await Promise.all([list.reload(), roster.refetch()]);
    } catch (e) {
      toast(toErr(e).message, "error");
    } finally {
      setSeeding(false);
    }
  }

  return (
    <div className="space-y-4">
      {roster.data && unseeded > 0 && (
        <Card className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted">{unseeded} of {roster.data.length} roster agents are not in the registry yet. Seeding creates them disabled-by-default definitions with minimal scopes.</p>
          <Button size="sm" onClick={seed} loading={seeding}>Seed roster</Button>
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Card className="min-w-0">
          <CardHeader title="Agent definitions" description="Each agent has a unique identity and explicit, non-inherited scopes." actions={<Button size="sm" variant="primary" onClick={() => setCreating(true)}>New agent</Button>} />
          <div className="mb-3 flex flex-wrap items-end gap-2">
            <label className="flex min-w-40 flex-1 flex-col gap-1 text-xs font-medium text-muted">Search<Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="key or name" /></label>
            <Select label="Status" value={status} onChange={setStatus} options={[["", "All"], ["draft", "Draft"], ["enabled", "Enabled"], ["disabled", "Disabled"], ["retired", "Retired"]]} />
          </div>
          {list.loading ? <LoadingState label="Loading agents" lines={4} /> : list.error ? <ErrBox error={list.error} onRetry={list.reload} /> : list.items.length === 0 ? (
            <EmptyState title="No agents" description={q || status ? "Nothing matches these filters." : "Create one from a template, or seed the roster."} />
          ) : (
            <ul className="space-y-1.5" aria-label="Agents">
              {list.items.map((a) => (
                <li key={a.id}>
                  <button type="button" onClick={() => setSelected(a.id)} aria-current={selected === a.id ? "true" : undefined}
                    className={`w-full rounded-lg border px-3 py-2 text-left transition-colors hover:bg-white/5 ${selected === a.id ? "border-accent/60 bg-accent/5" : "border-line"}`}>
                    <span className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">{a.name}</span><StatusBadge s={a.status} />{a.builtin && <Badge>roster</Badge>}</span>
                    <span className="mt-0.5 block font-mono text-xs text-muted">{a.key} · v{a.version}</span>
                    {a.role && <span className="block truncate text-xs text-muted">{a.role}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {list.hasMore && <div className="mt-3 flex justify-center"><Button size="sm" onClick={list.loadMore} loading={list.loadingMore}>Load more</Button></div>}
        </Card>
        <div className="min-w-0">
          {selected ? <AgentDetail key={selected} id={selected} onChanged={list.reload} onGone={() => { setSelected(null); void list.reload(); }} />
            : <EmptyState title="Select an agent" description="Configure it, review its permissions, versions and performance, or assign it a task." />}
        </div>
      </div>
      <CreateAgentDialog open={creating} onClose={() => setCreating(false)} onCreated={(a) => { setCreating(false); setSelected(a.id); void list.reload(); }} />
    </div>
  );
}
