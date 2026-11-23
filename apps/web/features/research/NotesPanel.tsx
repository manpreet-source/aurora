"use client";

import { useState } from "react";
import { Button, Card, CardHeader, EmptyState, Field, LoadingState, Textarea, useToast } from "@/components/ui";
import { useApiQuery } from "@/lib/api/hooks";
import { formatRelative } from "@/lib/format";
import { researchApi, toErrorInfo, type NoteOut, type PaperOut } from "./api";
import { ErrorBox, SelectField } from "./parts";

export function NotesPanel({ projectId, canWrite, papers }: { projectId: string; canWrite: boolean; papers: PaperOut[] }) {
  const { toast } = useToast();
  const [v, setV] = useState(0);
  const q = useApiQuery((s) => researchApi.notes(projectId, s), ["notes", projectId, v]);
  const [body, setBody] = useState("");
  const [paperId, setPaperId] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const reload = () => setV((x) => x + 1);
  const titleOf = (id: string | null) => (id ? (papers.find((p) => p.id === id)?.title ?? "a paper") : null);

  async function add() {
    setBusy(true);
    try {
      await researchApi.addNote(projectId, { body: body.trim(), paper_id: paperId || null });
      setBody("");
      toast("Note added", "ok");
      reload();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setBusy(false);
    }
  }
  async function save(n: NoteOut) {
    try {
      await researchApi.updateNote(n.id, draft.trim());
      setEditing(null);
      reload();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    }
  }
  async function remove(n: NoteOut) {
    if (!window.confirm("Delete this note? This cannot be undone.")) return;
    try {
      await researchApi.removeNote(n.id);
      toast("Note deleted", "ok");
      reload();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    }
  }

  return (
    <div className="space-y-4">
      {canWrite && (
        <Card>
          <CardHeader title="New note" description="Notes are your own words. They are stored as written and never treated as verified evidence." />
          <form onSubmit={(e) => { e.preventDefault(); if (body.trim()) void add(); }} className="space-y-3">
            <Field label="Note">{(p) => <Textarea {...p} required maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)} />}</Field>
            <Field label="Attach to a paper (optional)">
              {(p) => (
                <SelectField {...p} value={paperId} onChange={setPaperId}>
                  <option value="">Project-level note</option>
                  {papers.map((x) => <option key={x.id} value={x.id}>{x.title.slice(0, 80)}</option>)}
                </SelectField>
              )}
            </Field>
            <Button type="submit" variant="primary" loading={busy} disabled={!body.trim()}>Add note</Button>
          </form>
        </Card>
      )}
      {q.loading && !q.data ? (
        <LoadingState label="Loading notes" />
      ) : q.error && !q.data ? (
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      ) : !q.data || q.data.length === 0 ? (
        <EmptyState title="No notes yet" description="Notes you write about this project or its papers appear here." />
      ) : (
        <ul className="space-y-2">
          {q.data.map((n) => (
            <li key={n.id} className="rounded-lg border border-line p-3">
              {editing === n.id ? (
                <div className="space-y-2">
                  <Textarea aria-label="Edit note" value={draft} maxLength={20000} onChange={(e) => setDraft(e.target.value)} />
                  <div className="flex gap-2">
                    <Button size="sm" variant="primary" disabled={!draft.trim()} onClick={() => void save(n)}>Save</Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
                  </div>
                </div>
              ) : (
                <>
                  <p className="whitespace-pre-wrap text-sm">{n.body}</p>
                  <p className="mt-2 flex flex-wrap items-center gap-x-3 text-xs text-muted">
                    <span>{formatRelative(n.updated_at)}</span>
                    {titleOf(n.paper_id) && <span>on {titleOf(n.paper_id)}</span>}
                    {canWrite && (
                      <>
                        <button type="button" className="underline" onClick={() => { setEditing(n.id); setDraft(n.body); }}>Edit</button>
                        <button type="button" className="text-danger underline" onClick={() => void remove(n)}>Delete</button>
                      </>
                    )}
                  </p>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
