"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ErrorState, Skeleton, Tabs, UnavailableNote, useToast } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import type { MemoryRecordOut, MemoryStats } from "@/lib/api/types";
import { memoryApi, toErrorInfo, type ErrorInfo } from "./api";
import { DocumentsPanel } from "./DocumentsPanel";
import { GraphPanel } from "./GraphPanel";
import { RetrievalDebugger } from "./RetrievalDebugger";
import { ReviewPanel } from "./ReviewPanel";
import { CreateDialog, DetailDialog } from "./RecordDialogs";
import { RecordsPanel } from "./RecordsPanel";
import { SearchPanel } from "./SearchPanel";
import { label } from "./util";

export function KnowledgeView() {
  const { toast } = useToast();
  const [perms, setPerms] = useState<string[] | null>(null);
  const [permError, setPermError] = useState<ErrorInfo | null>(null);
  const [stats, setStats] = useState<MemoryStats | null>(null);
  const [statsError, setStatsError] = useState<ErrorInfo | null>(null);
  const [tab, setTab] = useState("records");
  const [version, setVersion] = useState(0);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<MemoryRecordOut | null>(null);
  const [purging, setPurging] = useState(false);

  const refreshStats = useCallback(async () => {
    try {
      setStats(await memoryApi.stats());
      setStatsError(null);
    } catch (e) {
      setStatsError(toErrorInfo(e));
    }
  }, []);

  useEffect(() => {
    memoryApi.me().then((m) => setPerms(m.permissions), (e) => setPermError(toErrorInfo(e)));
  }, []);
  const has = (p: string) => perms !== null && (perms.includes("*") || perms.includes(p));
  const canRead = has("memory:read");
  const canWrite = has("memory:write");
  const canManage = has("memory:manage");
  useEffect(() => {
    if (canRead) void refreshStats();
  }, [canRead, refreshStats]);
  const canDocs = has("documents:read");
  const canGraph = has("knowledge:read");
  const canReview = has("consolidation:read");
  const canEmbed = has("embeddings:read");

  const changed = useCallback(() => {
    setVersion((v) => v + 1);
    void refreshStats();
  }, [refreshStats]);

  async function purge() {
    setPurging(true);
    try {
      await memoryApi.purgeExpired();
      toast("Expired records purged", "ok");
      changed();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setPurging(false);
    }
  }

  if (permError) return <ErrorState title="Could not load your permissions" message={permError.message} requestId={permError.requestId} />;
  if (perms !== null && !(canRead || canDocs || canGraph || canReview))
    return <ErrorState title="No access to knowledge" message="Your role includes none of memory:read, documents:read, knowledge:read or consolidation:read. Ask a workspace owner for access." />;

  const quarantined = stats?.quarantined ?? 0;
  const memTabs = canRead ? [
    { id: "records", label: "Records", content: <RecordsPanel version={version} onOpen={setSelected} emptyHint={canWrite ? "Add a record to start building reference knowledge." : "No records are visible to you."} /> },
    { id: "search", label: "Search", content: <SearchPanel onOpen={setSelected} /> },
  ] : [];
  const tabs = [
    ...memTabs,
    ...(canDocs ? [{ id: "documents", label: "Documents", content: <DocumentsPanel canWrite={has("documents:write")} /> }] : []),
    ...(canGraph ? [{ id: "graph", label: "Graph", content: <GraphPanel /> }] : []),
    ...(canReview ? [{ id: "review", label: "Review", content: <ReviewPanel canManage={has("consolidation:manage")} /> }] : []),
    ...(canRead || canDocs ? [{ id: "retrieval", label: "Retrieval debugger", content: <RetrievalDebugger canMemory={canRead} canDocs={canDocs} canEmbeddings={canEmbed} /> }] : []),
    ...(canRead ? [{ id: "quarantine", label: `Quarantine${quarantined ? ` (${quarantined})` : ""}`, content: (
      <div className="space-y-3">
        <p className="text-sm text-muted">Records held back by the poisoning guard. They are never used in retrieval until a manager releases them.</p>
        <RecordsPanel fixedStatus="quarantined" version={version} onOpen={setSelected} emptyHint="No records are quarantined." />
      </div>
    ) }] : []),
  ];
  const activeTab = tabs.some((t) => t.id === tab) ? tab : (tabs[0]?.id ?? "records");

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Knowledge</h1>
          <p className="mt-1 max-w-xl text-sm text-muted">Records, documents and a knowledge graph with provenance and verification. Everything is retrieved as untrusted data. Saving one does not train or change any model.</p>
        </div>
        <div className="flex gap-2">
          {canRead && canManage && <Button loading={purging} disabled={stats?.expired_pending_purge === 0} onClick={() => void purge()}>Purge expired{stats?.expired_pending_purge ? ` (${stats.expired_pending_purge})` : ""}</Button>}
          {canRead && canWrite && <Button variant="primary" onClick={() => setCreating(true)}>Add record</Button>}
        </div>
      </header>

      {canRead && <section aria-label="Knowledge statistics">
        {statsError ? (
          <Card><UnavailableNote>Statistics could not be loaded: {statsError.message}{statsError.requestId ? ` (request id ${statsError.requestId})` : ""}. <button type="button" className="underline" onClick={() => void refreshStats()}>Retry</button></UnavailableNote></Card>
        ) : !stats ? <Skeleton className="h-20 w-full" /> : (
          <Card className="grid gap-4 sm:grid-cols-4">
            <Stat name="Records" value={formatNumber(stats.total)} />
            <Stat name="Quarantined" value={formatNumber(stats.quarantined)} warn={stats.quarantined > 0} />
            <Stat name="Unverified" value={formatNumber(stats.by_verification.unverified ?? 0)} />
            <div>
              <p className="text-xs text-muted">Embedding</p>
              <p className="mt-1 flex flex-wrap items-center gap-1.5 font-mono text-sm">{stats.embedding_model}<Badge tone="warm">non-neural</Badge></p>
            </div>
            {Object.keys(stats.by_kind).length > 0 && (
              <p className="text-xs text-muted sm:col-span-4">By kind: {Object.entries(stats.by_kind).map(([k, n]) => `${label(k)} ${n}`).join(" · ")}</p>
            )}
          </Card>
        )}
      </section>}

      {perms === null ? <Skeleton className="h-40 w-full" /> : <Tabs label="Knowledge views" items={tabs} value={activeTab} onChange={setTab} />}

      {canWrite && <CreateDialog open={creating} onClose={() => setCreating(false)} onSaved={(r) => { setCreating(false); toast(r.status === "quarantined" ? "Saved, but quarantined by the safety scan" : "Record saved", r.status === "quarantined" ? "error" : "ok"); changed(); }} />}
      <DetailDialog
        record={selected}
        canWrite={canWrite}
        canManage={canManage}
        onClose={() => setSelected(null)}
        onChanged={(r) => { setSelected(r); toast("Record updated", "ok"); changed(); }}
        onDeleted={() => { setSelected(null); toast("Record deleted", "ok"); changed(); }}
      />
    </div>
  );
}

function Stat({ name, value, warn }: { name: string; value: string; warn?: boolean }) {
  return (
    <div>
      <p className="text-xs text-muted">{name}</p>
      <p className={`mt-1 text-2xl font-semibold tabular-nums ${warn ? "text-warm" : ""}`}>{value}</p>
    </div>
  );
}
