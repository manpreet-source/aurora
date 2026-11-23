"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, Field, Input, LoadingState, Textarea, useToast } from "@/components/ui";
import { useApiQuery, useCursorList } from "@/lib/api/hooks";
import { researchApi, toErrorInfo, type ComparisonOut, type PaperOut } from "./api";
import { ErrorBox, SelectField, VerificationBadge } from "./parts";
import { authorsLine, doiHref, safeHref, sourceLabel } from "./util";

export function PapersPanel({ projectId, canWrite, version, onChanged }: { projectId: string; canWrite: boolean; version: number; onChanged: () => void }) {
  const { toast } = useToast();
  const papers = useCursorList((c, s) => researchApi.papers(projectId, c, s), (p) => p.id, ["papers", projectId, version]);
  const citations = useApiQuery((s) => researchApi.citations(projectId, s), ["citations", projectId, version]);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [cmp, setCmp] = useState<ComparisonOut | null>(null);
  const [cmpBusy, setCmpBusy] = useState(false);
  const [removing, setRemoving] = useState<PaperOut | null>(null);

  const byId = new Map(papers.items.map((p) => [p.id, p]));
  const titleOf = (id: string) => byId.get(id)?.title ?? `paper ${id.slice(0, 8)}`;

  async function compare() {
    setCmpBusy(true);
    try {
      setCmp(await researchApi.compare(projectId, [...picked]));
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setCmpBusy(false);
    }
  }

  async function remove(p: PaperOut) {
    try {
      await researchApi.removePaper(p.id);
      toast("Paper removed", "ok");
      setRemoving(null);
      setPicked((s) => { const n = new Set(s); n.delete(p.id); return n; });
      onChanged();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">A paper&apos;s claims are labelled Published. Only a person with non-paper evidence can mark a hypothesis Verified.</p>
        <div className="flex gap-2">
          <Button size="sm" disabled={picked.size < 2 || picked.size > 10} loading={cmpBusy} onClick={() => void compare()}>
            Compare selected ({picked.size})
          </Button>
          {canWrite && <Button size="sm" variant="primary" onClick={() => setAdding(true)}>Add paper manually</Button>}
        </div>
      </div>

      {papers.loading ? (
        <LoadingState label="Loading papers" />
      ) : papers.error ? (
        <ErrorBox error={papers.error} onRetry={() => void papers.reload()} />
      ) : papers.items.length === 0 ? (
        <EmptyState title="No papers in this project" description="Search the literature and import records, or add one by hand. Fields you leave empty stay empty." />
      ) : (
        <ul className="space-y-2">
          {papers.items.map((p) => {
            const expanded = open === p.id;
            const href = safeHref(p.url);
            const doi = doiHref(p.doi);
            return (
              <li key={p.id} className="rounded-lg border border-line p-3">
                <div className="flex items-start gap-3">
                  <input type="checkbox" aria-label={`Select ${p.title} for comparison`} checked={picked.has(p.id)} className="mt-1 size-4 shrink-0"
                    onChange={() => setPicked((s) => { const n = new Set(s); if (n.has(p.id)) n.delete(p.id); else n.add(p.id); return n; })} />
                  <div className="min-w-0 flex-1">
                    <button type="button" aria-expanded={expanded} onClick={() => setOpen(expanded ? null : p.id)} className="text-left text-sm font-medium hover:underline">
                      {p.title}
                    </button>
                    <p className="mt-0.5 text-xs text-muted">{authorsLine(p.authors)}</p>
                    <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                      <VerificationBadge status={p.verification} />
                      <Badge>{sourceLabel(p.source)}</Badge>
                      {p.published_date && <span>{p.published_date}</span>}
                      {p.venue && <span>{p.venue}</span>}
                    </p>
                    {expanded && (
                      <div className="mt-3 space-y-2 text-xs text-muted">
                        <p>{p.abstract || "No abstract recorded."}</p>
                        <p>Licence: {p.license ?? "unknown"}{p.attribution ? `. ${p.attribution}` : ""}</p>
                        <p className="flex gap-3">
                          {href && <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent underline">Open source page</a>}
                          {doi && <a href={doi} target="_blank" rel="noopener noreferrer" className="text-accent underline">DOI</a>}
                        </p>
                      </div>
                    )}
                  </div>
                  {canWrite && <Button size="sm" variant="ghost" aria-label={`Remove ${p.title}`} onClick={() => setRemoving(p)}>Remove</Button>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {papers.hasMore && <Button size="sm" variant="ghost" loading={papers.loadingMore} onClick={() => void papers.loadMore()}>Load more papers</Button>}

      {cmp && <ComparisonCard cmp={cmp} titleOf={titleOf} onClose={() => setCmp(null)} />}

      <Card>
        <CardHeader title="Citation links" description="Which paper cites which. Both papers must be in this project." />
        {citations.loading && !citations.data ? (
          <LoadingState label="Loading citations" lines={2} />
        ) : citations.error && !citations.data ? (
          <ErrorBox error={citations.error} onRetry={() => void citations.refetch()} />
        ) : (
          <>
            {citations.data && citations.data.length > 0 ? (
              <ul className="mb-4 space-y-1.5 text-sm">
                {citations.data.map((c) => (
                  <li key={c.id}>
                    <span className="font-medium">{titleOf(c.citing_paper_id)}</span> <span className="text-muted">cites</span>{" "}
                    <span className="font-medium">{titleOf(c.cited_paper_id)}</span>
                    {c.context && <span className="block text-xs text-muted">&ldquo;{c.context}&rdquo;</span>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mb-4 text-sm text-muted">No citation links recorded.</p>
            )}
            {canWrite && papers.items.length >= 2 && <CitationForm projectId={projectId} papers={papers.items} onDone={onChanged} />}
          </>
        )}
      </Card>

      {adding && <AddPaperDialog projectId={projectId} onClose={() => setAdding(false)} onDone={() => { setAdding(false); onChanged(); }} />}
      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title="Remove this paper?"
        description={removing?.title}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button>
            <Button variant="danger" onClick={() => removing && void remove(removing)}>Remove paper</Button>
          </>
        }
      />
    </div>
  );
}

function ComparisonCard({ cmp, titleOf, onClose }: { cmp: ComparisonOut; titleOf: (id: string) => string; onClose: () => void }) {
  return (
    <Card>
      <CardHeader title="Side-by-side comparison" description="Rule-based and lexical, not a semantic judgement." actions={<Button size="sm" variant="ghost" onClick={onClose}>Close</Button>} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[32rem] text-left text-xs">
          <caption className="sr-only">Comparison of selected papers</caption>
          <thead>
            <tr className="border-b border-line text-muted">
              <th scope="col" className="py-2 pr-3 font-medium">Field</th>
              {cmp.paper_ids.map((id) => <th key={id} scope="col" className="py-2 pr-3 font-medium">{titleOf(id)}</th>)}
              <th scope="col" className="py-2 font-medium">Agree</th>
            </tr>
          </thead>
          <tbody>
            {cmp.rows.map((r) => (
              <tr key={r.field} className="border-b border-line/60 align-top">
                <th scope="row" className="py-2 pr-3 font-medium">{r.field}</th>
                {cmp.paper_ids.map((id) => <td key={id} className="py-2 pr-3 text-muted">{fmt(r.values[id])}</td>)}
                <td className="py-2 text-muted">{r.agree === null ? "not comparable" : r.agree ? "yes" : "no"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-muted">Shared terms: {cmp.shared_terms.length ? cmp.shared_terms.join(", ") : "none found"}</p>
      {cmp.notes.map((n, i) => <p key={i} className="mt-1 text-xs text-muted">{n}</p>)}
    </Card>
  );
}

function fmt(v: unknown): string {
  if (v === null || v === undefined || v === "") return "empty";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "empty";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function CitationForm({ projectId, papers, onDone }: { projectId: string; papers: PaperOut[]; onDone: () => void }) {
  const { toast } = useToast();
  const [citing, setCiting] = useState("");
  const [cited, setCited] = useState("");
  const [context, setContext] = useState("");
  const [busy, setBusy] = useState(false);
  const valid = citing && cited && citing !== cited;
  async function submit() {
    setBusy(true);
    try {
      await researchApi.addCitation(projectId, { citing_paper_id: citing, cited_paper_id: cited, context: context.trim() || null });
      toast("Citation link added", "ok");
      setContext("");
      onDone();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setBusy(false);
    }
  }
  const opts = (
    <>
      <option value="">Choose a paper</option>
      {papers.map((p) => <option key={p.id} value={p.id}>{p.title.slice(0, 80)}</option>)}
    </>
  );
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (valid) void submit(); }} className="grid gap-3 sm:grid-cols-2">
      <Field label="Citing paper">{(p) => <SelectField {...p} value={citing} onChange={setCiting}>{opts}</SelectField>}</Field>
      <Field label="Cited paper" error={citing && citing === cited ? "Choose two different papers." : null}>
        {(p) => <SelectField {...p} value={cited} onChange={setCited}>{opts}</SelectField>}
      </Field>
      <div className="sm:col-span-2">
        <Field label="Context (optional)">{(p) => <Input {...p} maxLength={1000} value={context} onChange={(e) => setContext(e.target.value)} />}</Field>
      </div>
      <div><Button type="submit" variant="secondary" loading={busy} disabled={!valid}>Link papers</Button></div>
    </form>
  );
}

function AddPaperDialog({ projectId, onClose, onDone }: { projectId: string; onClose: () => void; onDone: () => void }) {
  const { toast } = useToast();
  const [f, setF] = useState({ title: "", authors: "", abstract: "", published_date: "", doi: "", url: "", venue: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (v: string) => setF((s) => ({ ...s, [k]: v }));
  const valid = f.title.trim().length > 0;
  async function submit() {
    setBusy(true);
    setErr(null);
    try {
      await researchApi.addPaper(projectId, {
        title: f.title.trim(),
        authors: f.authors.split(";").map((a) => a.trim()).filter(Boolean),
        abstract: f.abstract.trim(),
        published_date: f.published_date || null,
        doi: f.doi.trim() || null,
        url: f.url.trim() || null,
        venue: f.venue.trim() || null,
      });
      toast("Paper added", "ok");
      onDone();
    } catch (e) {
      setErr(toErrorInfo(e).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open onClose={onClose} title="Add a paper manually" description="Only the title is required. Anything you leave blank stays blank."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!valid} onClick={() => void submit()}>Add paper</Button></>}>
      <form onSubmit={(e) => { e.preventDefault(); if (valid) void submit(); }} className="space-y-3">
        <Field label="Title">{(p) => <Input {...p} required maxLength={500} value={f.title} onChange={(e) => set("title")(e.target.value)} />}</Field>
        <Field label="Authors" hint="Separate with semicolons.">{(p) => <Input {...p} value={f.authors} onChange={(e) => set("authors")(e.target.value)} />}</Field>
        <Field label="Abstract">{(p) => <Textarea {...p} maxLength={20000} value={f.abstract} onChange={(e) => set("abstract")(e.target.value)} />}</Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Published date">{(p) => <Input {...p} type="date" value={f.published_date} onChange={(e) => set("published_date")(e.target.value)} />}</Field>
          <Field label="Venue">{(p) => <Input {...p} value={f.venue} onChange={(e) => set("venue")(e.target.value)} />}</Field>
          <Field label="DOI">{(p) => <Input {...p} value={f.doi} onChange={(e) => set("doi")(e.target.value)} />}</Field>
          <Field label="URL">{(p) => <Input {...p} type="url" value={f.url} onChange={(e) => set("url")(e.target.value)} />}</Field>
        </div>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
