"use client";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, EmptyState, Input, LoadingState, Table, TBody, Td, Th, THead, Tr } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { expApi, toErrorInfo, type ErrorInfo } from "./api";
import { LoadError, Select } from "./shared";
import type { ExperimentOut } from "./types";
import { STATUSES, statusTone } from "./util";

export function RegistryPanel({ version, onOpen, canWrite, onCreate }: { version: number; onOpen: (id: string) => void; canWrite: boolean; onCreate: () => void }) {
  const [status, setStatus] = useState("");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [items, setItems] = useState<ExperimentOut[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<ErrorInfo | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setQ(qInput.trim()), 300);
    return () => clearTimeout(t);
  }, [qInput]);

  const load = useCallback(async (signal: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const p = await expApi.list({ status, q }, null, signal);
      if (signal.aborted) return;
      setItems(p.items);
      setCursor(p.next_cursor);
    } catch (e) {
      if (!signal.aborted) setError(toErrorInfo(e));
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [status, q]);

  const [tick, setTick] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    void load(c.signal);
    return () => c.abort();
  }, [load, version, tick]);

  async function loadMore() {
    if (!cursor) return;
    setMore(true);
    try {
      const p = await expApi.list({ status, q }, cursor);
      setItems((xs) => [...xs, ...p.items]);
      setCursor(p.next_cursor);
    } catch (e) {
      setError(toErrorInfo(e));
    } finally {
      setMore(false);
    }
  }

  const filtered = status !== "" || q !== "";
  return (
    <div className="space-y-4">
      <form role="search" aria-label="Filter experiments" onSubmit={(e) => e.preventDefault()} className="flex flex-wrap gap-3">
        <div className="min-w-48 flex-1">
          <label htmlFor="exp-q" className="sr-only">Search experiments</label>
          <Input id="exp-q" type="search" placeholder="Search title, question or hypothesis" value={qInput} onChange={(e) => setQInput(e.target.value)} />
        </div>
        <div className="w-44">
          <label htmlFor="exp-status" className="sr-only">Status</label>
          <Select id="exp-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </div>
      </form>
      {error ? (
        <LoadError error={error} onRetry={() => setTick((t) => t + 1)} />
      ) : loading ? (
        <LoadingState label="Loading experiments" lines={4} />
      ) : items.length === 0 ? (
        <EmptyState
          title={filtered ? "No experiments match" : "No experiments registered"}
          description={filtered ? "Change or clear the filters." : "An experiment records a question, a hypothesis, its configuration and every run, so results can be reproduced."}
          action={!filtered && canWrite ? <Button variant="primary" onClick={onCreate}>New experiment</Button> : undefined}
        />
      ) : (
        <>
          <Table caption="Registered experiments">
            <THead><Tr><Th>Title</Th><Th>Status</Th><Th>Executor</Th><Th className="text-right">Runs</Th><Th>Reproduced</Th><Th>Created</Th></Tr></THead>
            <TBody>
              {items.map((x) => (
                <Tr key={x.id}>
                  <Td className="max-w-xs">
                    <button type="button" onClick={() => onOpen(x.id)} className="text-left font-medium text-accent hover:underline">{x.title}</button>
                    <p className="mt-0.5 line-clamp-1 text-xs text-muted">{x.question}</p>
                  </Td>
                  <Td><Badge tone={statusTone(x.status)}>{x.status}</Badge></Td>
                  <Td className="font-mono text-xs">{x.executor}</Td>
                  <Td className="text-right tabular-nums">{x.run_count}</Td>
                  <Td>{x.reproducible === null ? <span className="text-muted">not yet</span> : x.reproducible ? <Badge tone="ok">reproducible</Badge> : <Badge tone="danger">not reproducible</Badge>}</Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{formatDateTime(x.created_at)}</Td>
                </Tr>
              ))}
            </TBody>
          </Table>
          {cursor && <div className="flex justify-center"><Button loading={more} onClick={() => void loadMore()}>Load more</Button></div>}
        </>
      )}
    </div>
  );
}
