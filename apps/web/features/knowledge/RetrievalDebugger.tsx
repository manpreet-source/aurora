"use client";

import { useRef, useState, type FormEvent } from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Input, LoadingState } from "@/components/ui";
import type { MemorySearchHit, SearchMode } from "@/lib/api/types";
import { toErrorInfo, type ErrorInfo } from "./api";
import { docsApi, retrievalApi } from "./ext-api";
import type { DocHitOut } from "./ext-types";
import { availabilityTone, truncate } from "./util";
import { useLoad } from "./use-load";

const MODES: SearchMode[] = ["hybrid", "keyword", "semantic"];

type Slot<T> = { data: T | null; error: ErrorInfo | null };

/** Shows exactly what retrieval returns for a query, with every score component and the embedding provider used. */
export function RetrievalDebugger({ canMemory, canDocs, canEmbeddings }: { canMemory: boolean; canDocs: boolean; canEmbeddings: boolean }) {
  const [query, setQuery] = useState("");
  const [k, setK] = useState(8);
  const [rerank, setRerank] = useState(true);
  const [busy, setBusy] = useState(false);
  const [asked, setAsked] = useState<string | null>(null);
  const [mem, setMem] = useState<Record<SearchMode, Slot<MemorySearchHit[]>> | null>(null);
  const [docs, setDocs] = useState<Slot<DocHitOut[]> | null>(null);
  const ctl = useRef<AbortController | null>(null);

  async function run(e: FormEvent) {
    e.preventDefault();
    const text = query.trim();
    if (!text) return;
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    setBusy(true);
    const slot = async <T,>(fn: () => Promise<T>): Promise<Slot<T>> => { try { return { data: await fn(), error: null }; } catch (x) { return { data: null, error: toErrorInfo(x) }; } };
    const [m, d] = await Promise.all([
      canMemory ? Promise.all(MODES.map((mode) => slot(() => retrievalApi.memory(text, mode, k, c.signal)))) : Promise.resolve(null),
      canDocs ? slot(() => docsApi.search(text, k, rerank, c.signal)) : Promise.resolve(null),
    ]);
    if (c.signal.aborted) return;
    setMem(m ? { hybrid: m[0]!, keyword: m[1]!, semantic: m[2]! } : null);
    setDocs(d);
    setAsked(text);
    setBusy(false);
  }

  return (
    <div className="space-y-4">
      {canEmbeddings && <Providers />}
      <form onSubmit={run} role="search" aria-label="Retrieval debugger" className="flex flex-wrap items-center gap-2">
        <Input aria-label="Query to debug" placeholder="Query to debug" className="min-w-56 flex-1" value={query} onChange={(e) => setQuery(e.target.value)} />
        <select aria-label="Results per source" className="h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm" value={k} onChange={(e) => setK(Number(e.target.value))}>{[4, 8, 16, 32].map((n) => <option key={n} value={n}>top {n}</option>)}</select>
        {canDocs && <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={rerank} onChange={(e) => setRerank(e.target.checked)} /> Rerank documents</label>}
        <Button type="submit" variant="primary" loading={busy} disabled={!query.trim() || (!canMemory && !canDocs)}>Run retrieval</Button>
      </form>
      {!canMemory && !canDocs && <p className="text-sm text-muted">Your role has neither memory:read nor documents:read, so there is nothing to retrieve.</p>}

      {busy ? <LoadingState label="Retrieving" lines={4} />
        : asked === null ? <EmptyState title="Debug a retrieval" description="Run a query to compare keyword, semantic and hybrid ranking over records, and cited chunk search over documents. Scores are shown as returned by the server." />
        : (
          <div className="space-y-6" aria-live="polite">
            {mem && (
              <section aria-labelledby="dbg-mem" className="space-y-2">
                <h2 id="dbg-mem" className="text-sm font-semibold">Memory records for “{truncate(asked, 80)}”</h2>
                <div className="grid gap-3 lg:grid-cols-3">
                  {MODES.map((mode) => <ModeColumn key={mode} mode={mode} slot={mem[mode]} />)}
                </div>
              </section>
            )}
            {docs && (
              <section aria-labelledby="dbg-doc" className="space-y-2">
                <h2 id="dbg-doc" className="text-sm font-semibold">Document chunks{rerank ? " (reranked)" : ""}</h2>
                {docs.error ? <ErrorState title="Document search failed" message={docs.error.message} requestId={docs.error.requestId} />
                  : !docs.data?.length ? <EmptyState title="No chunks matched" description="Either nothing is ingested yet or no chunk is similar to the query." />
                  : <ol className="space-y-2">{docs.data.map((h, i) => (
                    <li key={h.chunk.id} className="rounded-(--radius-card) border border-line bg-surface/60 p-3 text-sm">
                      <div className="flex flex-wrap items-center gap-1.5 text-xs"><Badge tone="accent">#{i + 1}</Badge><Badge>score {h.score.toFixed(3)}</Badge><Badge>{h.embedding_model}</Badge><Badge tone="warm">untrusted data</Badge><span className="text-muted">{h.citation.title} · chunk {h.citation.chunk_index}{h.citation.license ? ` · ${h.citation.license}` : " · licence unknown"}</span></div>
                      <p className="mt-2 whitespace-pre-wrap break-words text-muted">{truncate(h.chunk.text, 360)}</p>
                    </li>))}</ol>}
              </section>
            )}
          </div>
        )}
    </div>
  );
}

function ModeColumn({ mode, slot }: { mode: SearchMode; slot: Slot<MemorySearchHit[]> }) {
  return (
    <Card className="space-y-2 p-3">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">{mode}</h3>
      {slot.error ? <p role="alert" className="text-xs text-danger">{slot.error.message}{slot.error.requestId ? ` (request id ${slot.error.requestId})` : ""}</p>
        : !slot.data?.length ? <p className="text-xs text-muted">No results.</p>
        : <ol className="space-y-2">{slot.data.map((h, i) => (
          <li key={h.record.id} className="rounded-md border border-line p-2 text-xs">
            <div className="flex flex-wrap gap-1"><Badge tone="accent">#{i + 1}</Badge><Badge>{h.score.toFixed(3)}</Badge><Badge>kw {h.keyword_score.toFixed(2)}</Badge><Badge>sem {h.semantic_score.toFixed(2)}</Badge></div>
            <p className="mt-1 whitespace-pre-wrap break-words text-text">{truncate(h.record.content, 140)}</p>
            <p className="mt-1 text-muted">{h.record.verification.replace("_", " ")} · {h.embedding_model}</p>
          </li>))}</ol>}
    </Card>
  );
}

function Providers() {
  const p = useLoad((s) => retrievalApi.providers(s), []);
  const v = useLoad((s) => retrievalApi.vectorStats(s), []);
  return (
    <Card className="space-y-2">
      <h2 className="text-sm font-semibold">Embedding providers</h2>
      {p.loading ? <LoadingState label="Loading providers" lines={1} />
        : p.error ? <p className="text-sm text-muted"><span className="font-medium text-warm">Unavailable. </span>Provider list could not be loaded: {p.error.message}</p>
        : <ul className="grid gap-2 sm:grid-cols-2">{p.data?.map((x) => (
          <li key={x.name} className="rounded-md border border-line p-2 text-xs">
            <div className="flex flex-wrap items-center gap-1.5"><span className="font-mono text-sm text-text">{x.model}</span><Badge tone={availabilityTone(x.availability)}>{x.availability.replace("_", " ")}</Badge><Badge tone={x.neural ? "ok" : "warm"}>{x.neural ? "neural" : "non-neural"}</Badge></div>
            <p className="mt-1 text-muted">{x.name} · {x.kind} · dim {x.dim ?? "unknown"} · v{x.version}{x.detail ? ` · ${x.detail}` : ""}</p>
          </li>))}</ul>}
      {v.data && <p className="text-xs text-muted">{v.data.total} stored vectors{v.data.stale > 0 ? `, ${v.data.stale} stale (embedded with a different model or version than the current default)` : ", none stale"}.</p>}
    </Card>
  );
}
