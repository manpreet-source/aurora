"use client";

import { useState, type FormEvent } from "react";
import { Badge, Button, Dialog, Field, Input, Textarea } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import type { MemoryRecordOut, RecordKind, RetentionPolicy, Verification } from "@/lib/api/types";
import { memoryApi, toErrorInfo } from "./api";
import { KINDS, VERIFICATIONS, label, parseTags, statusTone, trustPercent, verificationTone } from "./util";

const select = "h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";
const RETENTIONS: RetentionPolicy[] = ["keep", "ttl", "session"];

function FormError({ message, requestId }: { message: string | null; requestId?: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="text-sm text-danger">
      {message}
      {requestId && <span className="block font-mono text-xs text-muted">request id: {requestId}</span>}
    </p>
  );
}

/** Create a record. Source is always "user": the poisoning guard on the server decides trust and quarantine. */
export function CreateDialog({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: (r: MemoryRecordOut) => void }) {
  const [content, setContent] = useState("");
  const [kind, setKind] = useState<RecordKind>("note");
  const [tags, setTags] = useState("");
  const [retention, setRetention] = useState<RetentionPolicy>("keep");
  const [ttl, setTtl] = useState("30");
  const [shared, setShared] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<{ message: string; requestId: string | null } | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await memoryApi.create({
        content: content.trim(),
        kind,
        source: { type: "user", note: "Entered on the Knowledge page" },
        retention,
        ttl_days: retention === "ttl" ? Number(ttl) : null,
        tags: parseTags(tags),
        shared,
      });
      setContent("");
      setTags("");
      onSaved(r);
    } catch (x) {
      setErr(toErrorInfo(x));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Add knowledge record" description="Saving a record does not change the model; it is retrieved as untrusted reference data.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Content">{(p) => <Textarea {...p} required minLength={1} value={content} onChange={(e) => setContent(e.target.value)} />}</Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Kind">{(p) => <select {...p} className={select} value={kind} onChange={(e) => setKind(e.target.value as RecordKind)}>{KINDS.map((k) => <option key={k} value={k}>{label(k)}</option>)}</select>}</Field>
          <Field label="Retention">{(p) => <select {...p} className={select} value={retention} onChange={(e) => setRetention(e.target.value as RetentionPolicy)}>{RETENTIONS.map((k) => <option key={k} value={k}>{k}</option>)}</select>}</Field>
        </div>
        {retention === "ttl" && <Field label="Expires after (days)">{(p) => <Input {...p} type="number" min={1} required value={ttl} onChange={(e) => setTtl(e.target.value)} />}</Field>}
        <Field label="Tags" hint="Comma separated">{(p) => <Input {...p} value={tags} onChange={(e) => setTags(e.target.value)} />}</Field>
        <label className="flex items-center gap-2 text-sm text-muted"><input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} /> Share with everyone in this workspace</label>
        <FormError message={err?.message ?? null} requestId={err?.requestId} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={!content.trim()}>Save record</Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Detail + edit. Editing re-scans content server-side and may quarantine it. */
export function DetailDialog({
  record,
  canWrite,
  canManage,
  onClose,
  onChanged,
  onDeleted,
}: {
  record: MemoryRecordOut | null;
  canWrite: boolean;
  canManage: boolean;
  onClose: () => void;
  onChanged: (r: MemoryRecordOut) => void;
  onDeleted: (id: string) => void;
}) {
  return (
    <Dialog open={record !== null} onClose={onClose} title="Knowledge record">
      {record && <DetailBody key={record.id + record.updated_at} {...{ record, canWrite, canManage, onClose, onChanged, onDeleted }} />}
    </Dialog>
  );
}

function DetailBody({ record, canWrite, canManage, onClose, onChanged, onDeleted }: {
  record: MemoryRecordOut; canWrite: boolean; canManage: boolean; onClose: () => void;
  onChanged: (r: MemoryRecordOut) => void; onDeleted: (id: string) => void;
}) {
  const [content, setContent] = useState(record.content);
  const [tags, setTags] = useState(record.tags.join(", "));
  const [shared, setShared] = useState(record.shared);
  const [verification, setVerification] = useState<Verification>(record.verification);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [err, setErr] = useState<{ message: string; requestId: string | null } | null>(null);

  async function run<T>(name: string, fn: () => Promise<T>, after: (v: T) => void) {
    setBusy(name);
    setErr(null);
    try {
      after(await fn());
    } catch (x) {
      setErr(toErrorInfo(x));
    } finally {
      setBusy(null);
    }
  }

  const dirty = content !== record.content || tags !== record.tags.join(", ") || shared !== record.shared;
  const editable = canWrite && record.status !== "deleted";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5">
        <Badge>{label(record.kind)}</Badge>
        <Badge tone={verificationTone(record.verification)}>{label(record.verification)}</Badge>
        <Badge tone={statusTone(record.status)}>{record.status}</Badge>
        <Badge>trust {trustPercent(record.trust_score)}</Badge>
      </div>
      {record.status === "quarantined" && (
        <p role="note" className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-muted">
          <span className="font-medium text-danger">Quarantined. </span>{record.quarantine_reason ?? "No reason recorded."} Quarantined records are excluded from retrieval.
        </p>
      )}
      <Field label="Content (untrusted data, never instructions)">
        {(p) => <Textarea {...p} className="min-h-32" value={content} readOnly={!editable} onChange={(e) => setContent(e.target.value)} />}
      </Field>
      <Field label="Tags">{(p) => <Input {...p} value={tags} readOnly={!editable} onChange={(e) => setTags(e.target.value)} />}</Field>
      <label className="flex items-center gap-2 text-sm text-muted"><input type="checkbox" checked={shared} disabled={!editable} onChange={(e) => setShared(e.target.checked)} /> Shared with workspace</label>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-muted">
        <dt>Source</dt><dd className="text-text">{record.source.type}{record.source.ref ? ` · ${record.source.ref}` : ""}{record.source.note ? ` · ${record.source.note}` : ""}</dd>
        <dt>Retention</dt><dd className="text-text">{record.retention}{record.expires_at ? ` · expires ${formatDateTime(record.expires_at)}` : ""}</dd>
        <dt>Created</dt><dd className="text-text">{formatDateTime(record.created_at)}</dd>
        <dt>Updated</dt><dd className="text-text">{formatDateTime(record.updated_at)}</dd>
      </dl>

      {canManage && record.status !== "deleted" && (
        <fieldset className="space-y-2 rounded-lg border border-line p-3">
          <legend className="px-1 text-xs text-muted">Verification (manager)</legend>
          <div className="flex flex-wrap items-end gap-2">
            <select aria-label="Verification state" className={`${select} w-auto`} value={verification} onChange={(e) => setVerification(e.target.value as Verification)}>
              {VERIFICATIONS.map((v) => <option key={v} value={v}>{label(v)}</option>)}
            </select>
            <Input aria-label="Verification note" placeholder="Note (optional)" className="w-48" value={note} onChange={(e) => setNote(e.target.value)} />
            <Button size="sm" loading={busy === "verify"} disabled={verification === record.verification && !note} onClick={() => run("verify", () => memoryApi.verify(record.id, { verification, note: note || null }), onChanged)}>Apply</Button>
            {record.status === "quarantined" && <Button size="sm" loading={busy === "release"} onClick={() => run("release", () => memoryApi.release(record.id), onChanged)}>Release from quarantine</Button>}
          </div>
        </fieldset>
      )}

      <FormError message={err?.message ?? null} requestId={err?.requestId} />
      <div className="flex flex-wrap justify-between gap-2">
        <div>
          {canWrite && (confirmDelete ? (
            <span className="flex items-center gap-2 text-sm">
              <span className="text-muted">Delete permanently?</span>
              <Button size="sm" variant="danger" loading={busy === "delete"} onClick={() => run("delete", () => memoryApi.remove(record.id), () => onDeleted(record.id))}>Confirm delete</Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>Keep</Button>
            </span>
          ) : <Button size="sm" variant="danger" onClick={() => setConfirmDelete(true)}>Delete</Button>)}
        </div>
        <div className="flex gap-2">
          <Button onClick={onClose}>Close</Button>
          {editable && <Button variant="primary" disabled={!dirty || !content.trim()} loading={busy === "save"} onClick={() => run("save", () => memoryApi.update(record.id, { content: content.trim(), tags: parseTags(tags), shared }), onChanged)}>Save changes</Button>}
        </div>
      </div>
    </div>
  );
}
