"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { usePolling } from "@/lib/api/hooks/use-polling";
import type { ApprovalOut } from "@/lib/api/types";
import { formatDateTime, formatRelative } from "@/lib/format";
import { securityApi, toErr } from "./api";
import { ErrBox, mono, RiskBadge } from "./shared";

/** Pending approvals awaiting a human decision. Polls while the tab is visible. Each approval is bound to the exact
 *  action/resource/context shown here; the server enforces single use, expiry and the no-self-approval rule. */
export function ApprovalInbox({ canApprove, userId, onCount }: { canApprove: boolean; userId: string | null; onCount?: (n: number) => void }) {
  const q = usePolling(async (s) => {
    const p = await securityApi.approvals({ status: "pending" }, s);
    onCount?.(p.items.length);
    return p;
  }, { intervalMs: 15000 });
  const { toast } = useToast();
  const [target, setTarget] = useState<{ a: ApprovalOut; decision: "approve" | "reject" } | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!target) return;
    setBusy(true);
    try {
      await securityApi.decide(target.a.id, { decision: target.decision, note: note.trim() || null });
      toast(target.decision === "approve" ? "Approved. The approval is bound to this exact action and can be used once." : "Rejected.", "ok");
      setTarget(null); setNote(""); await q.refetch();
    } catch (e) { toast(toErr(e).message, "error"); await q.refetch(); } finally { setBusy(false); }
  }

  const items = q.data?.items ?? [];
  return (
    <Card>
      <CardHeader
        title="Approval inbox"
        description="Requests waiting for a human decision. Refreshes every 15 seconds. A decision applies only to the exact action shown."
        actions={<Button size="sm" variant="ghost" onClick={() => void q.refetch()} loading={q.loading && q.data !== undefined}>Refresh</Button>}
      />
      {q.data === undefined && q.error ? <ErrBox error={toErr(q.error)} onRetry={() => void q.refetch()} /> :
        q.data === undefined ? <LoadingState label="Loading approval inbox" /> :
        items.length === 0 ? <EmptyState title="Inbox clear" description="Nothing is waiting for approval. Requests appear when a policy requires a human decision." /> : (
        <ul className="space-y-3" aria-label="Pending approvals">
          {items.map((a) => {
            const own = a.requested_by === userId;
            const selfBlocked = own && (a.risk_level === "high" || a.risk_level === "critical");
            return (
              <li key={a.id} className="rounded-(--radius-card) border border-line-strong p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-medium">{a.action}</span>
                  <RiskBadge level={a.risk_level} />
                  {own && <Badge tone="accent">your request</Badge>}
                </div>
                {a.resource && <p className="mt-1 break-all text-xs text-muted">Resource: <span className="font-mono">{a.resource}</span></p>}
                <p className="mt-1 text-xs text-muted">
                  Requested <span title={formatDateTime(a.created_at)}>{formatRelative(a.created_at)}</span> · expires <span title={formatDateTime(a.expires_at)}>{formatRelative(a.expires_at)}</span>
                </p>
                {Object.keys(a.context).length > 0 && (
                  <details className="mt-2 text-xs text-muted"><summary className="cursor-pointer">Bound context</summary><pre className={`${mono} mt-1 max-h-48 overflow-auto whitespace-pre-wrap`}>{JSON.stringify(a.context, null, 2)}</pre></details>
                )}
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button size="sm" variant="primary" disabled={!canApprove || selfBlocked} onClick={() => setTarget({ a, decision: "approve" })}>Approve</Button>
                  <Button size="sm" variant="danger" disabled={!canApprove} onClick={() => setTarget({ a, decision: "reject" })}>Reject</Button>
                  {!canApprove ? <span className="text-xs text-muted">Deciding needs the security:approve permission.</span>
                    : selfBlocked && <span className="text-xs text-muted">You cannot approve your own high-risk request. Another approver is needed.</span>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {q.data !== undefined && q.error ? <p role="status" className="mt-3 text-xs text-warm">Could not refresh; showing the last loaded inbox. {toErr(q.error).message}</p> : null}
      <Dialog
        open={target !== null} onClose={() => setTarget(null)}
        title={target?.decision === "approve" ? "Approve request" : "Reject request"}
        description={target ? `${target.a.action}${target.a.resource ? ` on ${target.a.resource}` : ""} (${target.a.risk_level} risk)` : undefined}
        footer={<><Button variant="ghost" onClick={() => setTarget(null)}>Cancel</Button>
          <Button variant={target?.decision === "approve" ? "primary" : "danger"} onClick={() => void submit()} loading={busy}>{target?.decision === "approve" ? "Approve" : "Reject"}</Button></>}
      >
        <Field label="Note (optional)">{(f) => <Textarea {...f} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </Dialog>
    </Card>
  );
}
