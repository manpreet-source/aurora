"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, LoadingState, Textarea, useToast } from "@/components/ui";
import { usePolling } from "@/lib/api/hooks";
import { formatDateTime } from "@/lib/format";
import { ARTIFACT_KINDS, innovationApi, toErrorInfo, type ArtifactKind, type ArtifactOut, type IdeaOut } from "./api";
import type { Me } from "./IdeaDetail";
import { ErrorBox } from "./parts";
import { formatBytes, has } from "./util";

export function ArtifactsPanel({ idea, me, onUpdated }: { idea: IdeaOut; me: Me; onUpdated: (i: IdeaOut) => void }) {
  const list = usePolling((s) => innovationApi.artifacts(idea.id, s), { deps: ["artifacts", idea.id, idea.artifact_count] });
  const [open, setOpen] = useState<string | null>(null);
  const canWrite = has(me.perms, "innovation:write");

  async function added(): Promise<void> {
    try {
      onUpdated(await innovationApi.idea(idea.id));
    } catch {
      await list.refetch();
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_22rem]">
      <Card>
        <CardHeader title="Artifacts" description="Content is shown as plain text and is never executed here. Hashes are the stored SHA-256." />
        {list.loading && !list.data ? (
          <LoadingState label="Loading artifacts" />
        ) : list.error && !list.data ? (
          <ErrorBox error={list.error} title="Could not load artifacts" onRetry={() => void list.refetch()} />
        ) : list.data && list.data.length === 0 ? (
          <EmptyState title="No artifacts yet" description="Add notes, designs, code or tests. Code and tests can then be run in the sandbox." />
        ) : (
          <ul className="space-y-2">
            {list.data?.map((a) => (
              <ArtifactRow key={a.id} a={a} open={open === a.id} onToggle={() => setOpen(open === a.id ? null : a.id)} />
            ))}
          </ul>
        )}
      </Card>
      {canWrite ? <AddArtifact ideaId={idea.id} onAdded={() => void added()} /> : <Card><p className="text-sm text-muted">Your role does not include innovation:write, so artifacts cannot be added.</p></Card>}
    </div>
  );
}

function ArtifactRow({ a, open, onToggle }: { a: ArtifactOut; open: boolean; onToggle: () => void }) {
  return (
    <li className="rounded-lg border border-line bg-bg-2 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <span className="text-sm font-medium">{a.name}</span>
          <span className="ml-2 inline-flex gap-1.5 align-middle"><Badge tone={a.kind === "code" || a.kind === "tests" ? "accent" : "neutral"}>{a.kind}</Badge>{a.language && <Badge>{a.language}</Badge>}</span>
          <p className="mt-0.5 break-all font-mono text-[11px] text-muted">{formatBytes(a.size)} · sha256 {a.sha256.slice(0, 16)}… · {formatDateTime(a.created_at)}</p>
        </div>
        <Button size="sm" aria-expanded={open} onClick={onToggle}>{open ? "Hide content" : "View content"}</Button>
      </div>
      {open && <Content id={a.id} />}
    </li>
  );
}

function Content({ id }: { id: string }) {
  const c = usePolling((s) => innovationApi.artifactContent(id, s), { deps: ["artifact-content", id] });
  if (c.loading && c.data === undefined) return <LoadingState label="Loading content" lines={2} className="mt-3" />;
  if (c.error && c.data === undefined) return <div className="mt-3"><ErrorBox error={c.error} title="Could not load content" onRetry={() => void c.refetch()} /></div>;
  return (
    <pre tabIndex={0} aria-label="Artifact content" className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-bg p-3 font-mono text-xs">
      {c.data || "(empty)"}
    </pre>
  );
}

function AddArtifact({ ideaId, onAdded }: { ideaId: string; onAdded: () => void }) {
  const { toast } = useToast();
  const [kind, setKind] = useState<ArtifactKind>("note");
  const [name, setName] = useState("");
  const [language, setLanguage] = useState("");
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(): Promise<void> {
    if (!name.trim()) {
      setError("Name is required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await innovationApi.addArtifact(ideaId, { kind, name: name.trim(), content, language: language.trim() || null });
      toast("Artifact added", "ok");
      setName(""); setContent(""); setLanguage("");
      onAdded();
    } catch (e) {
      const info = toErrorInfo(e);
      setError(`${info.message}${info.requestId ? ` (request id ${info.requestId})` : ""}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title="Add artifact" />
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <Field label="Kind">
          {(p) => (
            <select value={kind} onChange={(e) => setKind(e.target.value as ArtifactKind)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm" {...p}>
              {ARTIFACT_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          )}
        </Field>
        <Field label="Name">{(p) => <Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} {...p} />}</Field>
        <Field label="Language (optional)">{(p) => <Input value={language} placeholder="python" onChange={(e) => setLanguage(e.target.value)} {...p} />}</Field>
        <Field label="Content">{(p) => <Textarea value={content} onChange={(e) => setContent(e.target.value)} className="min-h-40 font-mono text-xs" spellCheck={false} {...p} />}</Field>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <Button type="submit" variant="primary" loading={busy}>Add artifact</Button>
      </form>
    </Card>
  );
}
