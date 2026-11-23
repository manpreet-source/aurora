"use client";

import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { Badge, Button, Card, Dialog, EmptyState, ErrorState, Field, Input, LoadingState, Textarea, useToast } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { formatRelative } from "@/lib/format";
import { toErrorInfo } from "./api";
import { docsApi } from "./ext-api";
import type { DocStatus, DocumentOut } from "./ext-types";
import { useLoad } from "./use-load";
import type { BadgeTone } from "@/components/ui";

const MAX_FILE = 1_000_000;
const TEXT_TYPES = /\.(txt|md|markdown|csv|json|log|py|ts|js)$/i;
const select = "h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";
const STATUSES: DocStatus[] = ["queued", "processing", "stored", "duplicate", "rejected", "failed"];

const tone = (s: DocStatus): BadgeTone => (s === "stored" ? "ok" : s === "rejected" || s === "failed" ? "danger" : s === "duplicate" ? "warm" : "accent");

export function DocumentsPanel({ canWrite }: { canWrite: boolean }) {
  const { toast } = useToast();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [dq, setDq] = useState("");
  const [open, setOpen] = useState<DocumentOut | null>(null);
  const [adding, setAdding] = useState(false);
  const { data, error, loading, reload } = useLoad((s) => docsApi.list({ status, q: dq }, null, s), [status, dq]);

  useEffect(() => { const t = setTimeout(() => setDq(q.trim()), 300); return () => clearTimeout(t); }, [q]);
  const pending = data?.items.some((d) => d.status === "queued" || d.status === "processing") ?? false;
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [pending, reload]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2" role="search" aria-label="Filter documents">
        <Input aria-label="Filter documents by title" placeholder="Filter by title" className="min-w-48 flex-1" value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Document status" className={select} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option>{STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        {canWrite && <Button variant="primary" onClick={() => setAdding(true)}>Ingest document</Button>}
      </div>
      <p className="text-xs text-muted">Pipeline: validate, extract, chunk, de-duplicate, classify (rule-based), embed, store. Document text is untrusted data and is scanned before storage. Licence and reliability stay unknown unless you set them.</p>

      {loading && !data ? <LoadingState label="Loading documents" lines={3} />
        : error ? <ErrorState title="Could not load documents" message={error.message} requestId={error.requestId} onRetry={reload} />
        : !data || data.items.length === 0 ? <EmptyState title={dq || status ? "No documents match" : "No documents yet"} description={dq || status ? "Clear the filters to see everything." : canWrite ? "Ingest pasted text or a text file to build a searchable, cited corpus." : "No documents are visible to you."} />
        : (
          <ul className="space-y-3" aria-label="Documents" aria-busy={loading}>
            {data.items.map((d) => (
              <li key={d.id} className="rounded-(--radius-card) border border-line bg-surface/60 transition-colors hover:border-line-strong">
                <button type="button" onClick={() => setOpen(d)} className="block w-full p-4 text-left">
                  <p className="break-words text-sm font-medium text-text">{d.title}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <Badge tone={tone(d.status)}>{d.status}</Badge>
                    <Badge>{d.collection}</Badge>
                    <Badge>{d.doc_class} (rule-based)</Badge>
                    <Badge>{formatNumber(d.chunk_count)} chunks</Badge>
                    {d.embedding_model && <Badge tone={d.embedding_neural ? "ok" : "warm"}>{d.embedding_model}{d.embedding_neural ? "" : " · non-neural"}</Badge>}
                    <span className="ml-auto text-xs text-muted">{formatRelative(d.updated_at)}</span>
                  </div>
                  {d.reject_reason && <p className="mt-2 text-xs text-danger">{d.reject_reason}</p>}
                  {d.status === "duplicate" && <p className="mt-2 text-xs text-muted">Identical content already stored.</p>}
                </button>
              </li>
            ))}
          </ul>
        )}
      {data?.items.length ? <p className="text-xs text-muted" aria-live="polite">{data.items.length} shown{data.next_cursor ? " (more exist; narrow the filter)" : ""}.</p> : null}

      <IngestDialog open={adding} onClose={() => setAdding(false)} onDone={(d) => { setAdding(false); toast(`Queued “${d.title}”`, "ok"); reload(); }} />
      <DocDialog doc={open} canWrite={canWrite} onClose={() => setOpen(null)} onChanged={() => { setOpen(null); reload(); }} />
    </div>
  );
}

function IngestDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (d: DocumentOut) => void }) {
  const [title, setTitle] = useState("");
  const [collection, setCollection] = useState("default");
  const [text, setText] = useState("");
  const [license, setLicense] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  function pick(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    if (f.size > MAX_FILE || (!f.type.startsWith("text/") && !TEXT_TYPES.test(f.name))) {
      setErr("Only plain-text files up to 1 MB can be read in the browser. Paste the text instead.");
      return;
    }
    f.text().then((t) => { setText(t); setErr(null); if (!title) setTitle(f.name.replace(/\.[^.]+$/, "")); }, () => setErr("Could not read that file."));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const d = await docsApi.ingest({ title: title.trim(), text, collection: collection.trim() || "default", source: { license: license.trim() || null, source_url: url.trim() || null } });
      setTitle(""); setText(""); setLicense(""); setUrl("");
      onDone(d);
    } catch (x) {
      const i = toErrorInfo(x);
      setErr(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Ingest document" description="Ingestion runs as a background task. You will see its status in the list.">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Title">{(p) => <Input {...p} required maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <Field label="Collection">{(p) => <Input {...p} maxLength={80} value={collection} onChange={(e) => setCollection(e.target.value)} />}</Field>
        <Field label="Text file (optional)" hint="Read locally in your browser; plain text only.">{(p) => <input {...p} type="file" accept="text/*,.md,.csv,.json,.log" onChange={pick} className="block w-full text-sm text-muted file:mr-3 file:rounded-md file:border file:border-line-strong file:bg-bg-2 file:px-3 file:py-1.5 file:text-text" />}</Field>
        <Field label="Content">{(p) => <Textarea {...p} required rows={7} maxLength={2_000_000} value={text} onChange={(e) => setText(e.target.value)} />}</Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Licence (optional)" hint="Left blank = unknown.">{(p) => <Input {...p} maxLength={200} value={license} onChange={(e) => setLicense(e.target.value)} />}</Field>
          <Field label="Source URL (optional)">{(p) => <Input {...p} type="url" maxLength={1000} value={url} onChange={(e) => setUrl(e.target.value)} />}</Field>
        </div>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={!title.trim() || !text.trim()}>Ingest</Button>
        </div>
      </form>
    </Dialog>
  );
}

function DocDialog({ doc, canWrite, onClose, onChanged }: { doc: DocumentOut | null; canWrite: boolean; onClose: () => void; onChanged: () => void }) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const chunks = useLoad((s) => (doc && doc.status === "stored" ? docsApi.chunks(doc.id, s) : Promise.resolve(null)), [doc?.id, doc?.status]);

  async function act(kind: "reingest" | "delete") {
    if (!doc) return;
    if (kind === "delete" && !window.confirm("Delete this document, its chunks and vectors? This cannot be undone.")) return;
    setBusy(true);
    try {
      if (kind === "reingest") await docsApi.reingest(doc.id); else await docsApi.remove(doc.id);
      toast(kind === "reingest" ? "Re-ingest queued" : "Document deleted", "ok");
      onChanged();
    } catch (e) { toast(toErrorInfo(e).message, "error"); } finally { setBusy(false); }
  }

  return (
    <Dialog open={doc !== null} onClose={onClose} title={doc?.title ?? "Document"} description={doc ? `${doc.status} · ${doc.collection} · ${formatNumber(doc.char_count)} characters` : undefined}
      footer={doc && canWrite ? <><Button loading={busy} onClick={() => void act("reingest")}>Re-ingest</Button><Button variant="danger" loading={busy} onClick={() => void act("delete")}>Delete</Button></> : undefined}>
      {doc && (
        <div className="space-y-3 text-sm">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
            <dt className="text-muted">SHA-256</dt><dd className="break-all font-mono">{doc.sha256}</dd>
            <dt className="text-muted">Class</dt><dd>{doc.doc_class} (rule-based)</dd>
            <dt className="text-muted">Embedding</dt><dd>{doc.embedding_model ? `${doc.embedding_model} (${doc.embedding_neural ? "neural" : "non-neural"})` : "none yet"}</dd>
            <dt className="text-muted">Licence</dt><dd>{String(doc.source.license ?? "unknown")}</dd>
            <dt className="text-muted">Source</dt><dd className="break-all">{String(doc.source.source_url ?? "not provided")}</dd>
          </dl>
          {doc.reject_reason && <p className="text-danger">{doc.reject_reason}</p>}
          {doc.status === "stored" && (
            <Card className="max-h-56 overflow-y-auto">
              {chunks.loading ? <LoadingState label="Loading chunks" lines={2} />
                : chunks.error ? <p className="text-danger">{chunks.error.message}</p>
                : <ol className="space-y-2" aria-label="Chunks">{chunks.data?.items.map((c) => <li key={c.id} className="whitespace-pre-wrap break-words text-xs text-muted"><span className="font-mono text-text">#{c.index}</span> {c.text.slice(0, 240)}{c.text.length > 240 ? "…" : ""}</li>)}</ol>}
            </Card>
          )}
        </div>
      )}
    </Dialog>
  );
}
