"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, Tabs, Textarea, useToast } from "@/components/ui";
import { useCursorList } from "@/lib/api/hooks";
import { formatDateTime, formatNumber } from "@/lib/format";
import { researchApi, toErrorInfo, type ErrorInfo, type ProjectOut } from "./api";
import { HypothesesPanel } from "./HypothesesPanel";
import { LiteraturePanel, SourceHealthCard } from "./LiteraturePanel";
import { NotesPanel } from "./NotesPanel";
import { PapersPanel } from "./PapersPanel";
import { ErrorBox } from "./parts";
import { ProjectsRail } from "./ProjectsRail";
import { ReportsPanel } from "./ReportsPanel";
import { has, splitTags } from "./util";

export function ResearchView() {
  const [perms, setPerms] = useState<string[] | null>(null);
  const [permError, setPermError] = useState<ErrorInfo | null>(null);
  const [project, setProject] = useState<ProjectOut | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    researchApi.me().then((m) => setPerms(m.permissions), (e) => setPermError(toErrorInfo(e)));
  }, []);

  const bump = useCallback(() => setVersion((v) => v + 1), []);
  const refreshProject = useCallback(async () => {
    if (!project) return;
    try {
      setProject(await researchApi.project(project.id));
    } catch {
      // counts stay as last known; panels surface their own errors
    }
    bump();
  }, [project, bump]);

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Research Laboratory</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted">
          Collect papers from scholarly sources, take notes, and track hypotheses with a strict verification status. Reports are built only from what is stored here. AURORA does not run experiments or verify claims on its own.
        </p>
      </header>
      {permError && <ErrorBox error={permError} title="Could not load your permissions" />}
      {perms !== null && !has(perms, "research:read") ? (
        <EmptyState title="Research is not available to your role" description="Your account does not include research:read." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
          <aside aria-label="Research projects">
            <ProjectsRail selectedId={project?.id ?? null} onSelect={setProject} canWrite={has(perms, "research:write")} version={version} onChanged={bump} />
          </aside>
          <section aria-label="Project workspace" className="min-w-0">
            {project ? (
              <ProjectWorkspace key={project.id} project={project} perms={perms} onProject={(p) => { setProject(p); bump(); }} onCounts={refreshProject} />
            ) : (
              <div className="space-y-4">
                <EmptyState title="Choose or create a project" description="Pick a project on the left to see its papers, notes, hypotheses and reports." />
                <SourceHealthCard />
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function ProjectWorkspace({ project, perms, onProject, onCounts }: { project: ProjectOut; perms: string[] | null; onProject: (p: ProjectOut) => void; onCounts: () => void }) {
  const [tab, setTab] = useState("overview");
  const [v, setV] = useState(0);
  const canWrite = has(perms, "research:write");
  const canSource = has(perms, "research:source");
  const canReport = has(perms, "research:report");
  const papers = useCursorList((c, s) => researchApi.papers(project.id, c, s), (p) => p.id, ["ws-papers", project.id, v]);
  const changed = () => { setV((x) => x + 1); onCounts(); };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{project.title}</h2>
        <Badge tone={project.status === "active" ? "ok" : "neutral"}>{project.status === "active" ? "Active" : "Archived"}</Badge>
        {project.domain && <Badge>{project.domain}</Badge>}
      </div>
      <Tabs
        label="Project sections"
        value={tab}
        onChange={setTab}
        items={[
          { id: "overview", label: "Overview", content: <Overview project={project} canWrite={canWrite} onProject={onProject} /> },
          { id: "literature", label: "Literature search", content: <LiteraturePanel projectId={project.id} canSource={canSource} canWrite={canWrite} onImported={changed} /> },
          { id: "papers", label: `Papers (${formatNumber(project.paper_count)})`, content: <PapersPanel projectId={project.id} canWrite={canWrite} version={v} onChanged={changed} /> },
          { id: "notes", label: `Notes (${formatNumber(project.note_count)})`, content: <NotesPanel projectId={project.id} canWrite={canWrite} papers={papers.items} /> },
          { id: "hypotheses", label: `Hypotheses (${formatNumber(project.hypothesis_count)})`, content: <HypothesesPanel projectId={project.id} canWrite={canWrite} papers={papers.items} onChanged={changed} /> },
          { id: "reports", label: "Reports", content: <ReportsPanel projectId={project.id} canReport={canReport} /> },
        ]}
      />
    </div>
  );
}

function Overview({ project, canWrite, onProject }: { project: ProjectOut; canWrite: boolean; onProject: (p: ProjectOut) => void }) {
  const { toast } = useToast();
  const [editing, setEditing] = useState(false);
  const [f, setF] = useState({ title: project.title, objective: project.objective, domain: project.domain, methodology: project.methodology, tags: project.tags.join(", ") });
  const [busy, setBusy] = useState(false);
  const [reviewing, setReviewing] = useState(false);

  async function save() {
    setBusy(true);
    try {
      onProject(await researchApi.updateProject(project.id, { title: f.title.trim(), objective: f.objective.trim(), domain: f.domain.trim(), methodology: f.methodology.trim(), tags: splitTags(f.tags) }));
      setEditing(false);
      toast("Project saved", "ok");
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setBusy(false);
    }
  }
  async function toggleArchive() {
    try {
      onProject(await researchApi.updateProject(project.id, { status: project.status === "active" ? "archived" : "active" }));
      toast(project.status === "active" ? "Project archived" : "Project restored", "ok");
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    }
  }
  async function requestReview() {
    setReviewing(true);
    try {
      const r = await researchApi.reviewRequest(project.id);
      toast(`Sent to the review queue (${r.status}). A different person must resolve it.`, "ok");
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setReviewing(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="Objective and method"
          actions={canWrite && !editing ? <Button size="sm" onClick={() => setEditing(true)}>Edit</Button> : undefined}
        />
        {editing ? (
          <form onSubmit={(e) => { e.preventDefault(); if (f.title.trim() && f.objective.trim()) void save(); }} className="space-y-3">
            <Field label="Title">{(p) => <Input {...p} required maxLength={200} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />}</Field>
            <Field label="Objective">{(p) => <Textarea {...p} required maxLength={4000} value={f.objective} onChange={(e) => setF({ ...f, objective: e.target.value })} />}</Field>
            <Field label="Domain">{(p) => <Input {...p} maxLength={120} value={f.domain} onChange={(e) => setF({ ...f, domain: e.target.value })} />}</Field>
            <Field label="Methodology">{(p) => <Textarea {...p} maxLength={4000} value={f.methodology} onChange={(e) => setF({ ...f, methodology: e.target.value })} />}</Field>
            <Field label="Tags" hint="Comma separated.">{(p) => <Input {...p} value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} />}</Field>
            <div className="flex gap-2">
              <Button type="submit" variant="primary" loading={busy}>Save</Button>
              <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
            </div>
          </form>
        ) : (
          <dl className="space-y-3 text-sm">
            <div><dt className="text-xs text-muted">Objective</dt><dd className="whitespace-pre-wrap">{project.objective}</dd></div>
            <div><dt className="text-xs text-muted">Methodology</dt><dd className="whitespace-pre-wrap">{project.methodology || "Not recorded."}</dd></div>
            <div><dt className="text-xs text-muted">Tags</dt><dd className="flex flex-wrap gap-1.5">{project.tags.length ? project.tags.map((t) => <Badge key={t}>{t}</Badge>) : "None"}</dd></div>
            <div><dt className="text-xs text-muted">Last updated</dt><dd>{formatDateTime(project.updated_at)}</dd></div>
          </dl>
        )}
      </Card>
      <div className="grid gap-3 sm:grid-cols-3">
        {[["Papers", project.paper_count], ["Hypotheses", project.hypothesis_count], ["Notes", project.note_count]].map(([l, n]) => (
          <Card key={l as string} className="p-4"><p className="text-xs text-muted">{l}</p><p className="mt-1 text-2xl font-semibold">{formatNumber(n as number)}</p></Card>
        ))}
      </div>
      {canWrite && (
        <Card>
          <CardHeader title="Actions" description="Review requests go to the collaboration review queue. They are not approvals." />
          <div className="flex flex-wrap gap-2">
            <Button loading={reviewing} onClick={() => void requestReview()}>Send findings for human review</Button>
            <Button variant="ghost" onClick={() => void toggleArchive()}>{project.status === "active" ? "Archive project" : "Restore project"}</Button>
          </div>
        </Card>
      )}
    </div>
  );
}
