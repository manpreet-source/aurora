"use client";
import { useId, useState } from "react";
import { Badge, Button, Dialog, EmptyState, Field, Input, LoadingState, Table, TBody, Td, Textarea, Th, THead, Tr, useToast } from "@/components/ui";
import { formatDateTime, formatNumber } from "@/lib/format";
import { expApi, toErrorInfo } from "./api";
import { LoadError } from "./shared";
import type { DatasetOut } from "./types";
import { isSha256, shortId } from "./util";
import { useLoad } from "./use-load";

export function DatasetsPanel({ canWrite }: { canWrite: boolean }) {
  const { data, error, loading, reload } = useLoad((s) => expApi.datasets(s), []);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<DatasetOut | null>(null);
  const { toast } = useToast();

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-xl text-sm text-muted">Datasets carry a license and source. Each version is immutable, so a run can be tied to exactly the data it used.</p>
        {canWrite && <Button variant="primary" onClick={() => setCreating(true)}>New dataset</Button>}
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : loading && !data ? <LoadingState label="Loading datasets" lines={3} /> : !data || data.length === 0 ? (
        <EmptyState title="No datasets registered" description="Register a dataset, then add an immutable version to pin it to experiments." action={canWrite ? <Button variant="primary" onClick={() => setCreating(true)}>New dataset</Button> : undefined} />
      ) : (
        <Table caption="Datasets">
          <THead><Tr><Th>Name</Th><Th>License</Th><Th>Source</Th><Th className="text-right">Versions</Th><Th>Created</Th></Tr></THead>
          <TBody>
            {data.map((d) => (
              <Tr key={d.id}>
                <Td>
                  <button type="button" onClick={() => setSelected(d)} className="text-left font-medium text-accent hover:underline">{d.name}</button>
                  {d.description && <p className="mt-0.5 line-clamp-1 text-xs text-muted">{d.description}</p>}
                </Td>
                <Td>{d.license}</Td>
                <Td className="max-w-56 break-words text-xs text-muted">{d.source}</Td>
                <Td className="text-right tabular-nums">{d.latest_version}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{formatDateTime(d.created_at)}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <DatasetCreate open={creating} onClose={() => setCreating(false)} onSaved={() => { setCreating(false); toast("Dataset registered", "ok"); reload(); }} />
      {selected && <VersionsDialog dataset={selected} canWrite={canWrite} onClose={() => setSelected(null)} onChanged={reload} />}
    </div>
  );
}

function DatasetCreate({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const formId = useId();
  const [f, setF] = useState({ name: "", description: "", license: "", source: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!f.name.trim()) errs.name = "Name is required.";
    if (!f.license.trim()) errs.license = "State the license (or 'unknown').";
    if (!f.source.trim()) errs.source = "Say where the data comes from.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setSaving(true);
    setServerError(null);
    try {
      await expApi.createDataset({ name: f.name.trim(), description: f.description.trim(), license: f.license.trim(), source: f.source.trim() });
      setF({ name: "", description: "", license: "", source: "" });
      onSaved();
    } catch (err) {
      const i = toErrorInfo(err);
      setServerError(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
    } finally {
      setSaving(false);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title="New dataset" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form={formId} loading={saving}>Register dataset</Button></>}>
      <form id={formId} onSubmit={(e) => void submit(e)} noValidate className="space-y-4">
        {serverError && <p role="alert" className="text-sm text-danger">{serverError}</p>}
        <Field label="Name" error={errors.name}>{(p) => <Input {...p} maxLength={120} value={f.name} onChange={set("name")} />}</Field>
        <Field label="License" error={errors.license}>{(p) => <Input {...p} maxLength={200} value={f.license} onChange={set("license")} />}</Field>
        <Field label="Source" error={errors.source}>{(p) => <Input {...p} maxLength={500} value={f.source} onChange={set("source")} />}</Field>
        <Field label="Description">{(p) => <Textarea {...p} className="min-h-16" maxLength={2000} value={f.description} onChange={set("description")} />}</Field>
      </form>
    </Dialog>
  );
}

function VersionsDialog({ dataset, canWrite, onClose, onChanged }: { dataset: DatasetOut; canWrite: boolean; onClose: () => void; onChanged: () => void }) {
  const { data, error, loading, reload } = useLoad((s) => expApi.versions(dataset.id, s), [dataset.id]);
  const [ref, setRef] = useState("");
  const [sha, setSha] = useState("");
  const [rows, setRows] = useState("");
  const [notes, setNotes] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!ref.trim()) errs.ref = "A content reference is required.";
    if (sha.trim() && !isSha256(sha.trim())) errs.sha = "Must be 64 lowercase hex characters.";
    const n = rows.trim() === "" ? null : Number(rows);
    if (n !== null && (!Number.isInteger(n) || n < 0)) errs.rows = "Row count must be a whole number, 0 or more.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setSaving(true);
    setServerError(null);
    try {
      await expApi.addVersion(dataset.id, { content_ref: ref.trim(), sha256: sha.trim() || null, row_count: n, notes: notes.trim() });
      setRef(""); setSha(""); setRows(""); setNotes("");
      toast("Version added (immutable)", "ok");
      reload();
      onChanged();
    } catch (err) {
      const i = toErrorInfo(err);
      setServerError(`${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open onClose={onClose} title={dataset.name} description={`${dataset.license} · ${dataset.source}`} footer={<Button onClick={onClose}>Close</Button>}>
      <div className="max-h-[60vh] space-y-5 overflow-y-auto pr-1">
        {error ? <LoadError error={error} onRetry={reload} /> : loading && !data ? <LoadingState label="Loading versions" lines={2} /> : !data || data.length === 0 ? (
          <p className="text-sm text-muted">No versions yet.</p>
        ) : (
          <ul className="space-y-2">
            {data.map((v) => (
              <li key={v.id} className="rounded-lg border border-line p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2"><Badge tone="accent">v{v.version}</Badge><span className="font-mono text-xs text-muted">{shortId(v.id)}</span><span className="text-xs text-muted">{formatDateTime(v.created_at)}</span></div>
                <p className="mt-1 break-all font-mono text-xs">{v.content_ref}</p>
                <p className="mt-1 text-xs text-muted">{v.row_count != null ? `${formatNumber(v.row_count)} rows` : "row count not recorded"} · {v.sha256 ? <span className="break-all font-mono">sha256 {v.sha256}</span> : "no checksum recorded"}</p>
                {v.notes && <p className="mt-1 text-xs">{v.notes}</p>}
              </li>
            ))}
          </ul>
        )}
        {canWrite && (
          <form onSubmit={(e) => void add(e)} noValidate className="space-y-3 border-t border-line pt-4" aria-label="Add dataset version">
            <h3 className="text-sm font-semibold">Add immutable version</h3>
            {serverError && <p role="alert" className="text-sm text-danger">{serverError}</p>}
            <Field label="Content reference" error={errors.ref} hint="Object storage id or a file path under datasets/.">{(p) => <Input {...p} maxLength={500} value={ref} onChange={(e) => setRef(e.target.value)} />}</Field>
            <Field label="SHA-256 (optional)" error={errors.sha}>{(p) => <Input {...p} className="font-mono text-xs" value={sha} onChange={(e) => setSha(e.target.value)} />}</Field>
            <Field label="Row count (optional)" error={errors.rows}>{(p) => <Input {...p} inputMode="numeric" value={rows} onChange={(e) => setRows(e.target.value)} />}</Field>
            <Field label="Notes">{(p) => <Textarea {...p} className="min-h-16" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
            <Button variant="primary" type="submit" loading={saving}>Add version</Button>
          </form>
        )}
      </div>
    </Dialog>
  );
}

