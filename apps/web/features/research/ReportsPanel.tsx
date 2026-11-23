"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, Dialog, EmptyState, Field, Input, LoadingState, useToast } from "@/components/ui";
import { useApiQuery, useCursorList } from "@/lib/api/hooks";
import { formatDateTime } from "@/lib/format";
import { downloadReport, researchApi, toErrorInfo, type ReportOut } from "./api";
import { ErrorBox } from "./parts";
import { REPORT_STATUS, triggerDownload } from "./util";

export function ReportsPanel({ projectId, canReport }: { projectId: string; canReport: boolean }) {
  const { toast } = useToast();
  const [v, setV] = useState(0);
  const list = useCursorList((c, s) => researchApi.reports(projectId, c, s), (r) => r.id, ["reports", projectId, v]);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const reload = () => setV((x) => x + 1);

  async function generate() {
    setBusy(true);
    try {
      const r = await researchApi.createReport({ project_id: projectId, title: title.trim() || null });
      toast(r.status === "empty" ? "Report created, but the project has no stored records yet." : "Report generated from stored records.", r.status === "integrity_failed" ? "error" : "ok");
      setTitle("");
      setOpenId(r.id);
      reload();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {canReport ? (
        <Card>
          <CardHeader title="Generate a report" description="Built only from records stored in this project. Nothing is invented, and empty sections say so." />
          <form onSubmit={(e) => { e.preventDefault(); void generate(); }} className="flex flex-wrap items-end gap-3">
            <div className="min-w-56 flex-1"><Field label="Title (optional)">{(p) => <Input {...p} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field></div>
            <Button type="submit" variant="primary" loading={busy}>Generate report</Button>
          </form>
        </Card>
      ) : (
        <p className="text-sm text-muted">Generating and exporting reports needs research:report.</p>
      )}
      {list.loading ? (
        <LoadingState label="Loading reports" />
      ) : list.error ? (
        <ErrorBox error={list.error} onRetry={() => void list.reload()} />
      ) : list.items.length === 0 ? (
        <EmptyState title="No reports for this project" description="Generate one once the project has papers, hypotheses or notes." />
      ) : (
        <ul className="space-y-2">
          {list.items.map((r) => {
            const st = REPORT_STATUS[r.status];
            return (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{r.title}</p>
                  <p className="text-xs text-muted">{formatDateTime(r.created_at)}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={st.tone}>{st.label}</Badge>
                  <Button size="sm" aria-expanded={openId === r.id} onClick={() => setOpenId(openId === r.id ? null : r.id)}>{openId === r.id ? "Hide" : "View"}</Button>
                </div>
                {openId === r.id && <div className="w-full"><ReportView id={r.id} canReport={canReport} onChanged={reload} onDeleted={() => { setOpenId(null); reload(); }} /></div>}
              </li>
            );
          })}
        </ul>
      )}
      {list.hasMore && <Button size="sm" variant="ghost" loading={list.loadingMore} onClick={() => void list.loadMore()}>Load more reports</Button>}
    </div>
  );
}

function ReportView({ id, canReport, onChanged, onDeleted }: { id: string; canReport: boolean; onChanged: () => void; onDeleted: () => void }) {
  const { toast } = useToast();
  const [v, setV] = useState(0);
  const q = useApiQuery((s) => researchApi.report(id, s), ["report", id, v]);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmDel, setConfirmDel] = useState(false);

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label);
    try {
      await fn();
    } catch (e) {
      toast(toErrorInfo(e).message, "error");
    } finally {
      setBusy(null);
    }
  }

  if (q.loading && !q.data) return <LoadingState label="Loading report" />;
  if (q.error && !q.data) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  const r: ReportOut | undefined = q.data;
  if (!r) return null;
  const exportable = r.status !== "integrity_failed";

  return (
    <div className="mt-3 space-y-4 border-t border-line pt-3">
      <div role={r.citation_check.ok ? "status" : "alert"} className={`rounded-lg border p-3 text-xs ${r.citation_check.ok ? "border-ok/40 bg-ok/5" : "border-danger/40 bg-danger/5"}`}>
        <p className="font-medium">{r.citation_check.ok ? "Citation integrity check passed" : "Citation integrity check failed"} ({r.citation_check.checked} checked)</p>
        {r.citation_check.detail && <p className="mt-1 text-muted">{r.citation_check.detail}</p>}
        {r.citation_check.unknown_citations.length > 0 && <p className="mt-1 text-muted">Unknown citations: {r.citation_check.unknown_citations.join(", ")}</p>}
        {!exportable && <p className="mt-1 text-danger">This report cannot be exported as final until the citations are fixed.</p>}
      </div>
      <p className="text-xs text-muted">Generated from: {Object.entries(r.generated_from).map(([k, n]) => `${n} ${k}`).join(", ") || "no stored records"}.</p>
      <div className="flex flex-wrap gap-2">
        {canReport && (
          <>
            <Button size="sm" loading={busy === "md"} disabled={!exportable} onClick={() => void run("md", async () => { const f = await downloadReport(id, "md"); triggerDownload(f.blob, f.filename); })}>Export Markdown</Button>
            <Button size="sm" loading={busy === "pdf"} disabled={!exportable} onClick={() => void run("pdf", async () => { const f = await downloadReport(id, "pdf"); triggerDownload(f.blob, f.filename); })}>Export PDF</Button>
            <Button size="sm" loading={busy === "check"} onClick={() => void run("check", async () => { const c = await researchApi.checkCitations(id); toast(c.ok ? "Citations verified against stored sources" : "Citation check found unknown citations", c.ok ? "ok" : "error"); setV((x) => x + 1); onChanged(); })}>Re-check citations</Button>
            <Button size="sm" variant="danger" onClick={() => setConfirmDel(true)}>Delete</Button>
          </>
        )}
      </div>
      {r.sections.map((s) => (
        <article key={s.key} className="rounded-lg border border-line p-3">
          <h3 className="text-sm font-semibold">{s.title}</h3>
          {s.empty && <p className="mt-1 text-xs text-warm">Nothing stored for this section.</p>}
          <pre className="mt-2 whitespace-pre-wrap break-words font-sans text-sm text-muted">{s.markdown}</pre>
          {s.record_refs.length > 0 && <p className="mt-2 text-[11px] text-muted">Built from: {s.record_refs.join(", ")}</p>}
        </article>
      ))}
      <Dialog open={confirmDel} onClose={() => setConfirmDel(false)} title="Delete this report?" description="The generated report is removed. Your stored papers and notes are not affected."
        footer={<><Button variant="ghost" onClick={() => setConfirmDel(false)}>Cancel</Button><Button variant="danger" onClick={() => void run("del", async () => { await researchApi.removeReport(id); setConfirmDel(false); toast("Report deleted", "ok"); onDeleted(); })}>Delete report</Button></>} />
    </div>
  );
}
