"use client";

import { useState } from "react";
import { Badge, Button, Dialog, EmptyState, Field, Input, LoadingState, Textarea, useToast } from "@/components/ui";
import { useCursorList } from "@/lib/api/hooks";
import { cn } from "@/lib/cn";
import { researchApi, toErrorInfo, type ProjectOut } from "./api";
import { ErrorBox, SelectField } from "./parts";
import { splitTags } from "./util";

export function ProjectsRail({
  selectedId,
  onSelect,
  canWrite,
  version,
  onChanged,
}: {
  selectedId: string | null;
  onSelect: (p: ProjectOut | null) => void;
  canWrite: boolean;
  version: number;
  onChanged: () => void;
}) {
  const [status, setStatus] = useState("active");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const list = useCursorList((c, s) => researchApi.projects({ status, q }, c, s), (p) => p.id, ["projects", status, q, version]);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Projects</h2>
        {canWrite && <Button size="sm" variant="primary" onClick={() => setCreating(true)}>New project</Button>}
      </div>
      <div className="grid gap-2">
        <Input type="search" aria-label="Search projects" placeholder="Search projects" value={q} onChange={(e) => setQ(e.target.value)} />
        <SelectField aria-label="Project status" value={status} onChange={setStatus}>
          <option value="active">Active</option>
          <option value="archived">Archived</option>
          <option value="">All</option>
        </SelectField>
      </div>
      {list.loading ? (
        <LoadingState label="Loading projects" />
      ) : list.error ? (
        <ErrorBox error={list.error} onRetry={() => void list.reload()} />
      ) : list.items.length === 0 ? (
        <EmptyState
          title={q || status !== "active" ? "No matching projects" : "No research projects yet"}
          description={canWrite ? "Create a project to collect papers, notes and hypotheses." : "Your role can read but not create projects."}
        />
      ) : (
        <ul className="space-y-1.5">
          {list.items.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                aria-current={p.id === selectedId ? "true" : undefined}
                onClick={() => onSelect(p)}
                className={cn(
                  "w-full rounded-lg border px-3 py-2.5 text-left transition-colors",
                  p.id === selectedId ? "border-accent/50 bg-accent/10" : "border-line hover:bg-white/6",
                )}
              >
                <span className="flex items-start justify-between gap-2">
                  <span className="min-w-0 truncate text-sm font-medium">{p.title}</span>
                  {p.status === "archived" && <Badge>Archived</Badge>}
                </span>
                <span className="mt-1 block text-xs text-muted">
                  {p.paper_count} papers, {p.hypothesis_count} hypotheses, {p.note_count} notes
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {list.hasMore && (
        <Button size="sm" variant="ghost" loading={list.loadingMore} onClick={() => void list.loadMore()}>Load more</Button>
      )}
      {creating && (
        <CreateProjectDialog
          onClose={() => setCreating(false)}
          onCreated={(p) => {
            setCreating(false);
            onChanged();
            onSelect(p);
          }}
        />
      )}
    </div>
  );
}

function CreateProjectDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (p: ProjectOut) => void }) {
  const { toast } = useToast();
  const [title, setTitle] = useState("");
  const [objective, setObjective] = useState("");
  const [domain, setDomain] = useState("");
  const [methodology, setMethodology] = useState("");
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const valid = title.trim().length > 0 && objective.trim().length > 0;

  async function submit() {
    setBusy(true);
    setErr(null);
    try {
      const p = await researchApi.createProject({
        title: title.trim(),
        objective: objective.trim(),
        domain: domain.trim(),
        methodology: methodology.trim(),
        tags: splitTags(tags),
      });
      toast("Project created", "ok");
      onCreated(p);
    } catch (e) {
      setErr(toErrorInfo(e).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="New research project"
      description="A project holds papers, notes and hypotheses for one question."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={!valid} onClick={() => void submit()}>Create project</Button>
        </>
      }
    >
      <form onSubmit={(e) => { e.preventDefault(); if (valid) void submit(); }} className="space-y-3">
        <Field label="Title">{(p) => <Input {...p} required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <Field label="Objective" hint="What question are you trying to answer?">
          {(p) => <Textarea {...p} required maxLength={4000} value={objective} onChange={(e) => setObjective(e.target.value)} />}
        </Field>
        <Field label="Domain (optional)">{(p) => <Input {...p} maxLength={120} value={domain} onChange={(e) => setDomain(e.target.value)} />}</Field>
        <Field label="Methodology (optional)">
          {(p) => <Textarea {...p} maxLength={4000} value={methodology} onChange={(e) => setMethodology(e.target.value)} />}
        </Field>
        <Field label="Tags (optional)" hint="Comma separated, up to 20.">{(p) => <Input {...p} value={tags} onChange={(e) => setTags(e.target.value)} />}</Field>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
