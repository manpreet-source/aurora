"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Button, EmptyState, ErrorState, Input, LoadingState } from "@/components/ui";
import type { MemoryListQuery, MemoryRecordOut, RecordKind, RecordStatus, Verification } from "@/lib/api/types";
import { memoryApi, toErrorInfo, type ErrorInfo } from "./api";
import { RecordRow } from "./RecordRow";
import { KINDS, STATUSES, VERIFICATIONS, label } from "./util";

const select = "h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";

/** Filterable, cursor-paginated list. `fixedStatus` pins the status filter (used by the quarantine view). */
export function RecordsPanel({ fixedStatus, version, onOpen, emptyHint }: {
  fixedStatus?: RecordStatus; version: number; onOpen: (r: MemoryRecordOut) => void; emptyHint: string;
}) {
  const [q, setQ] = useState("");
  const [dq, setDq] = useState("");
  const [kind, setKind] = useState<RecordKind | "">("");
  const [verification, setVerification] = useState<Verification | "">("");
  const [status, setStatus] = useState<RecordStatus | "">("");
  const [items, setItems] = useState<MemoryRecordOut[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const ctl = useRef<AbortController | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setDq(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  const query: MemoryListQuery = {
    q: dq || undefined,
    kind: kind || undefined,
    verification: verification || undefined,
    status: fixedStatus ?? (status || undefined),
  };
  const key = JSON.stringify(query);

  const load = useCallback(async (append: boolean, from: string | null) => {
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    append ? setMore(true) : setLoading(true);
    setError(null);
    try {
      const page = await memoryApi.list(JSON.parse(key) as MemoryListQuery, from, c.signal);
      setItems((prev) => (append ? [...prev, ...page.items] : page.items));
      setCursor(page.next_cursor);
    } catch (e) {
      if (c.signal.aborted) return;
      setError(toErrorInfo(e));
    } finally {
      if (!c.signal.aborted) {
        setLoading(false);
        setMore(false);
      }
    }
  }, [key]);

  useEffect(() => {
    void load(false, null);
    return () => ctl.current?.abort();
  }, [load, version]);

  const filtered = Boolean(dq || kind || verification || status);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2" role="search" aria-label="Filter records">
        <Input aria-label="Filter by text" placeholder="Filter by text" className="min-w-48 flex-1" value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Kind" className={select} value={kind} onChange={(e) => setKind(e.target.value as RecordKind | "")}>
          <option value="">All kinds</option>{KINDS.map((k) => <option key={k} value={k}>{label(k)}</option>)}
        </select>
        <select aria-label="Verification" className={select} value={verification} onChange={(e) => setVerification(e.target.value as Verification | "")}>
          <option value="">Any verification</option>{VERIFICATIONS.map((k) => <option key={k} value={k}>{label(k)}</option>)}
        </select>
        {!fixedStatus && (
          <select aria-label="Status" className={select} value={status} onChange={(e) => setStatus(e.target.value as RecordStatus | "")}>
            <option value="">Any status</option>{STATUSES.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        )}
        {filtered && <Button variant="ghost" onClick={() => { setQ(""); setDq(""); setKind(""); setVerification(""); setStatus(""); }}>Clear filters</Button>}
      </div>

      {loading ? <LoadingState label="Loading records" lines={4} />
        : error ? <ErrorState title="Could not load records" message={error.message} requestId={error.requestId} onRetry={() => void load(false, null)} />
        : items.length === 0 ? <EmptyState title={filtered ? "No records match these filters" : "Nothing here yet"} description={filtered ? "Try clearing a filter." : emptyHint} />
        : (
          <>
            <ul className="space-y-3" aria-label="Records">{items.map((r) => <RecordRow key={r.id} record={r} onOpen={onOpen} />)}</ul>
            {cursor && <div className="flex justify-center"><Button loading={more} onClick={() => void load(true, cursor)}>Load more</Button></div>}
          </>
        )}
    </div>
  );
}
