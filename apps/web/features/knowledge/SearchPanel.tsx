"use client";

import { useRef, useState, type FormEvent } from "react";
import { Badge, Button, EmptyState, ErrorState, Input, LoadingState } from "@/components/ui";
import type { MemoryRecordOut, MemorySearchHit, SearchMode, Verification } from "@/lib/api/types";
import { memoryApi, toErrorInfo, type ErrorInfo } from "./api";
import { RecordRow } from "./RecordRow";
import { VERIFICATIONS, label } from "./util";

const select = "h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";
const MODES: SearchMode[] = ["hybrid", "keyword", "semantic"];

export function SearchPanel({ onOpen }: { onOpen: (r: MemoryRecordOut) => void }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [minV, setMinV] = useState<Verification | "">("");
  const [hits, setHits] = useState<MemorySearchHit[] | null>(null);
  const [asked, setAsked] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const ctl = useRef<AbortController | null>(null);

  async function run(e?: FormEvent) {
    e?.preventDefault();
    const text = query.trim();
    if (!text) return;
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    setLoading(true);
    setError(null);
    try {
      const res = await memoryApi.search({ query: text, k: 10, mode, min_verification: minV || null }, c.signal);
      setHits(res);
      setAsked(text);
    } catch (x) {
      if (!c.signal.aborted) setError(toErrorInfo(x));
    } finally {
      if (!c.signal.aborted) setLoading(false);
    }
  }

  const model = hits?.[0]?.embedding_model;

  return (
    <div className="space-y-4">
      <form onSubmit={run} className="flex flex-wrap gap-2" role="search" aria-label="Search knowledge">
        <Input aria-label="Search query" placeholder="Search records by meaning and keywords" className="min-w-56 flex-1" value={query} onChange={(e) => setQuery(e.target.value)} />
        <select aria-label="Search mode" className={select} value={mode} onChange={(e) => setMode(e.target.value as SearchMode)}>{MODES.map((m) => <option key={m} value={m}>{m}</option>)}</select>
        <select aria-label="Minimum verification" className={select} value={minV} onChange={(e) => setMinV(e.target.value as Verification | "")}>
          <option value="">Any verification</option>{VERIFICATIONS.map((v) => <option key={v} value={v}>at least {label(v)}</option>)}
        </select>
        <Button type="submit" variant="primary" loading={loading} disabled={!query.trim()}>Search</Button>
      </form>
      <p className="text-xs text-muted">Semantic scoring uses a deterministic hashed character n-gram embedding. It is not a neural model and matches on surface similarity, not deep meaning.</p>

      {loading ? <LoadingState label="Searching" lines={3} />
        : error ? <ErrorState title="Search failed" message={error.message} requestId={error.requestId} onRetry={() => void run()} />
        : hits === null ? <EmptyState title="Search your knowledge" description="Quarantined, expired and deleted records are never returned." />
        : hits.length === 0 ? <EmptyState title={`No results for “${asked}”`} description="Try different words or a lower verification threshold." />
        : (
          <>
            <p className="text-xs text-muted" aria-live="polite">{hits.length} result{hits.length === 1 ? "" : "s"} for “{asked}”{model ? ` · embedding: ${model}` : ""}</p>
            <ul className="space-y-3" aria-label="Search results">
              {hits.map((h) => (
                <RecordRow key={h.record.id} record={h.record} onOpen={onOpen} extra={
                  <div className="flex flex-wrap gap-1.5 border-t border-line px-4 py-2 text-xs">
                    <Badge tone="accent">score {h.score.toFixed(3)}</Badge>
                    <Badge>keyword {h.keyword_score.toFixed(3)}</Badge>
                    <Badge>semantic {h.semantic_score.toFixed(3)}</Badge>
                  </div>
                } />
              ))}
            </ul>
          </>
        )}
    </div>
  );
}
