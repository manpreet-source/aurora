"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, LoadingState, UnavailableNote, useToast } from "@/components/ui";
import { useApiQuery } from "@/lib/api/hooks";
import { formatDateTime } from "@/lib/format";
import {
  researchApi,
  SOURCE_NAMES,
  toErrorInfo,
  type SearchPreviewOut,
  type SourceName,
  type SourceRecord,
} from "./api";
import { ErrorBox } from "./parts";
import { AVAILABILITY, authorsLine, doiHref, safeHref, SOURCE_STATUS_LABEL, sourceLabel } from "./util";

export function SourceHealthCard() {
  const q = useApiQuery((s) => researchApi.sources(s), ["sources"]);
  return (
    <Card>
      <CardHeader title="Literature sources" description="Live availability reported by each adapter. Nothing is searched until you ask." actions={<Button size="sm" variant="ghost" onClick={() => void q.refetch()}>Refresh</Button>} />
      {q.loading && !q.data ? (
        <LoadingState label="Loading sources" />
      ) : q.error && !q.data ? (
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      ) : !q.data || q.data.length === 0 ? (
        <UnavailableNote>The backend reported no source adapters.</UnavailableNote>
      ) : (
        <ul className="grid gap-2 sm:grid-cols-2">
          {q.data.map((s) => {
            const a = AVAILABILITY[s.availability];
            return (
              <li key={s.source} className="rounded-lg border border-line p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">{sourceLabel(s.source)}</span>
                  <Badge tone={a.tone}>{a.label}</Badge>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {s.live_verified ? "Live access verified." : "Live access not verified against the real service."} Limit {s.rate_limit_per_second}/s, {s.cache_entries} cached.
                </p>
                {s.detail && <p className="mt-1 text-xs text-muted">{s.detail}</p>}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

export function LiteraturePanel({ projectId, canSource, canWrite, onImported }: { projectId: string; canSource: boolean; canWrite: boolean; onImported: () => void }) {
  const { toast } = useToast();
  const [query, setQuery] = useState("");
  const [sources, setSources] = useState<SourceName[]>([...SOURCE_NAMES]);
  const [limit, setLimit] = useState(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<SearchPreviewOut | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [importing, setImporting] = useState(false);
  const key = (r: SourceRecord) => `${r.source}::${r.external_id}`;

  async function search() {
    setBusy(true);
    setError(null);
    setPicked(new Set());
    try {
      setResult(await researchApi.searchPreview(projectId, { query: query.trim(), sources, limit }));
    } catch (e) {
      setError(e);
      setResult(null);
    } finally {
      setBusy(false);
    }
  }

  async function importPicked() {
    if (!result) return;
    setImporting(true);
    try {
      const items = result.records.filter((r) => picked.has(key(r))).map((r) => [r.source, r.external_id] as [SourceName, string]);
      const out = await researchApi.importPapers(projectId, items);
      toast(`Imported ${out.length} paper${out.length === 1 ? "" : "s"}. Records were re-fetched by the server.`, "ok");
      setPicked(new Set());
      onImported();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setImporting(false);
    }
  }

  const toggleSource = (s: SourceName) => setSources((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s]));

  return (
    <div className="space-y-4">
      <SourceHealthCard />
      {!canSource ? (
        <UnavailableNote>Your role does not include research:source, so external search is not permitted.</UnavailableNote>
      ) : (
        <Card>
          <CardHeader title="Search the literature" description="Results are candidates only. Nothing is stored until you import it." />
          <form onSubmit={(e) => { e.preventDefault(); if (query.trim() && sources.length) void search(); }} className="space-y-3">
            <Field label="Query">{(p) => <Input {...p} required maxLength={500} value={query} onChange={(e) => setQuery(e.target.value)} />}</Field>
            <fieldset>
              <legend className="mb-1.5 text-xs font-medium text-muted">Sources</legend>
              <div className="flex flex-wrap gap-3">
                {SOURCE_NAMES.map((s) => (
                  <label key={s} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={sources.includes(s)} onChange={() => toggleSource(s)} className="size-4" />
                    {sourceLabel(s)}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-32">
                <Field label="Per source">
                  {(p) => <Input {...p} type="number" min={1} max={25} value={limit} onChange={(e) => setLimit(Math.min(25, Math.max(1, Number(e.target.value) || 1)))} />}
                </Field>
              </div>
              <Button type="submit" variant="primary" loading={busy} disabled={!query.trim() || sources.length === 0}>Search</Button>
            </div>
          </form>
        </Card>
      )}
      {error != null && <ErrorBox error={error} title="Search failed" onRetry={() => void search()} />}
      {result && <SourceErrors errors={result.errors} />}
      {result && result.records.length === 0 && (
        <EmptyState title="No records returned" description={result.errors.length ? "Some sources failed, see above. This is not the same as no matches." : "The selected sources returned no matches for this query."} />
      )}
      {result && result.records.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-muted" aria-live="polite">{result.records.length} candidate records. {picked.size} selected.</p>
            {canWrite ? (
              <Button variant="primary" size="sm" loading={importing} disabled={picked.size === 0} onClick={() => void importPicked()}>
                Import selected
              </Button>
            ) : (
              <span className="text-xs text-muted">Importing needs research:write.</span>
            )}
          </div>
          <ul className="space-y-2">
            {result.records.map((r) => (
              <RecordRow key={key(r)} r={r} checked={picked.has(key(r))} selectable={canWrite} onToggle={() => setPicked((p) => { const n = new Set(p); if (n.has(key(r))) n.delete(key(r)); else n.add(key(r)); return n; })} />
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function SourceErrors({ errors }: { errors: Array<Record<string, unknown>> }) {
  if (errors.length === 0) return null;
  return (
    <div role="status" className="rounded-lg border border-warm/40 bg-warm/5 p-3">
      <p className="text-sm font-medium text-warm">Partial results</p>
      <ul className="mt-1 space-y-0.5 text-xs text-muted">
        {errors.map((e, i) => (
          <li key={i}>
            <span className="font-medium text-text">{sourceLabel(String(e.source ?? "unknown"))}</span>: {SOURCE_STATUS_LABEL[e.status as keyof typeof SOURCE_STATUS_LABEL] ?? String(e.status ?? "failed")}
            {e.detail ? `. ${String(e.detail)}` : ""}
            {typeof e.retry_after_seconds === "number" ? ` Retry after ${e.retry_after_seconds}s.` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}

function RecordRow({ r, checked, selectable, onToggle }: { r: SourceRecord; checked: boolean; selectable: boolean; onToggle: () => void }) {
  const href = safeHref(r.url);
  const doi = doiHref(r.doi);
  return (
    <li className="rounded-lg border border-line p-3">
      <div className="flex items-start gap-3">
        {selectable && (
          <input type="checkbox" aria-label={`Select ${r.title}`} checked={checked} onChange={onToggle} className="mt-1 size-4 shrink-0" />
        )}
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium">{r.title}</p>
          <p className="mt-0.5 text-xs text-muted">{authorsLine(r.authors)}</p>
          <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <Badge>{sourceLabel(r.source)}</Badge>
            {r.published_date && <span>{r.published_date}</span>}
            {r.venue && <span>{r.venue}</span>}
            {r.cited_by_count !== null && <span>cited by {r.cited_by_count} (per source)</span>}
            <span>licence: {r.license ?? "unknown"}</span>
          </p>
          {r.abstract ? <p className="mt-2 line-clamp-4 text-xs text-muted">{r.abstract}</p> : <p className="mt-2 text-xs text-muted">The source provided no abstract.</p>}
          <p className="mt-2 flex flex-wrap gap-3 text-xs">
            {href && <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent underline">Open source page</a>}
            {doi && <a href={doi} target="_blank" rel="noopener noreferrer" className="text-accent underline">DOI</a>}
            <span className="text-muted">retrieved {formatDateTime(r.retrieved_at)}</span>
          </p>
          {r.attribution && <p className="mt-1 text-[11px] text-muted">{r.attribution}</p>}
        </div>
      </div>
    </li>
  );
}
