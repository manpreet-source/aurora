"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, Dialog, Field, Input, LoadingState, Textarea, useToast } from "@/components/ui";
import { usePolling } from "@/lib/api/hooks";
import { formatDateTime } from "@/lib/format";
import { innovationApi, toErrorInfo, type IdeaOut } from "./api";
import type { Me } from "./IdeaDetail";
import { ErrorBox } from "./parts";
import { reviewBlocker, shortId } from "./util";

export function ReviewPanel({ idea, me, onUpdated }: { idea: IdeaOut; me: Me; onUpdated: (i: IdeaOut) => void }) {
  const blocker = reviewBlocker(idea, me.perms, me.id);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Decision" description="A person other than the creator decides. Approval records the sign-off and artifact hashes; it deploys nothing." />
        {idea.stage === "approved_release" || idea.stage === "rejected" ? (
          <p className="text-sm">
            Decision made: <Badge tone={idea.stage === "approved_release" ? "ok" : "danger"}>{idea.stage === "approved_release" ? "Approved" : "Rejected"}</Badge>
            {idea.reviewed_by && <span className="ml-2 text-xs text-muted">by reviewer {shortId(idea.reviewed_by)}</span>}
          </p>
        ) : blocker ? (
          <p className="text-sm text-muted">{blocker}</p>
        ) : (
          <Decision idea={idea} onUpdated={onUpdated} />
        )}
      </Card>
      <ReleaseRecord idea={idea} />
    </div>
  );
}

function Decision({ idea, onUpdated }: { idea: IdeaOut; onUpdated: (i: IdeaOut) => void }) {
  const { toast } = useToast();
  const [note, setNote] = useState("");
  const [approval, setApproval] = useState("");
  const [confirm, setConfirm] = useState<"approve" | "reject" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const noteOk = note.trim().length >= 3;

  async function submit(decision: "approve" | "reject"): Promise<void> {
    setBusy(true);
    setError(null);
    try {
      const i = await innovationApi.review(idea.id, { decision, note: note.trim(), approval_id: approval.trim() || null });
      toast(decision === "approve" ? "Release record created. Nothing was deployed." : "Idea rejected", "ok");
      setConfirm(null);
      onUpdated(i);
    } catch (e) {
      const info = toErrorInfo(e);
      setConfirm(null);
      setError(
        info.status === 409 || info.code === "approval_required"
          ? `A security approval for innovation.release bound to this idea is required (${info.message}). Request it in Security, then paste its id.`
          : `${info.message}${info.requestId ? ` (request id ${info.requestId})` : ""}`,
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="space-y-3" onSubmit={(e) => e.preventDefault()}>
      <p className="text-xs text-muted">Review the artifacts, sandbox runs and evaluation first. Your note is stored with the decision.</p>
      <Field label="Review note (at least 3 characters)">{(p) => <Textarea value={note} maxLength={4000} onChange={(e) => setNote(e.target.value)} {...p} />}</Field>
      <Field label="Security approval id (if required)">{(p) => <Input value={approval} onChange={(e) => setApproval(e.target.value)} className="font-mono text-xs" {...p} />}</Field>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div className="flex gap-2">
        <Button variant="primary" disabled={!noteOk} onClick={() => setConfirm("approve")}>Approve</Button>
        <Button variant="danger" disabled={!noteOk} onClick={() => setConfirm("reject")}>Reject</Button>
      </div>
      <Dialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        title={confirm === "approve" ? "Approve this idea?" : "Reject this idea?"}
        description={confirm === "approve" ? "This records your approval and the artifact hashes. It does not deploy or release anything." : "The idea moves to Rejected."}
        footer={<><Button onClick={() => setConfirm(null)}>Cancel</Button><Button variant={confirm === "reject" ? "danger" : "primary"} loading={busy} onClick={() => confirm && void submit(confirm)}>Confirm {confirm}</Button></>}
      >
        <p className="text-sm text-muted">&ldquo;{idea.title}&rdquo;</p>
      </Dialog>
    </form>
  );
}

function ReleaseRecord({ idea }: { idea: IdeaOut }) {
  const has = idea.release_record_id !== null;
  const r = usePolling((s) => innovationApi.releaseRecord(idea.id, s), { deps: ["release", idea.id, idea.release_record_id], enabled: has });
  return (
    <Card>
      <CardHeader title="Release record" />
      {!has ? (
        <p className="text-sm text-muted">No release record. One exists only after a human approves the idea.</p>
      ) : r.loading && !r.data ? (
        <LoadingState label="Loading release record" lines={2} />
      ) : r.error && !r.data ? (
        <ErrorBox error={r.error} title="Could not load release record" onRetry={() => void r.refetch()} />
      ) : r.data ? (
        <div className="space-y-3 text-sm">
          <p><Badge tone="ok">Approved</Badge> <span className="text-xs text-muted">{formatDateTime(r.data.created_at)} by {shortId(r.data.approved_by)}</span></p>
          <p className="text-xs text-muted">{r.data.deploys_nothing ? "This record deploys nothing." : "Deployment flag is not set as expected; treat with caution."}</p>
          <p className="whitespace-pre-wrap">{r.data.note}</p>
          <div>
            <h3 className="mb-1 text-xs font-semibold text-muted">Artifact hashes at approval</h3>
            {Object.keys(r.data.artifact_hashes).length === 0 ? <p className="text-xs text-muted">None.</p> : (
              <ul className="space-y-1 text-xs">
                {Object.entries(r.data.artifact_hashes).map(([k, v]) => <li key={k} className="break-all"><span className="font-mono">{k}</span>: <span className="font-mono text-muted">{v}</span></li>)}
              </ul>
            )}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
