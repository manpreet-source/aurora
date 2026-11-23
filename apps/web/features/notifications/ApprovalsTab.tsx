"use client";
import { useState } from "react";
import { Badge, Button, Dialog, EmptyState, ErrorState, Field, LoadingState, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api/endpoints";
import { describeError, isApiError } from "@/lib/api/errors";
import { usePolling } from "@/lib/api/hooks/use-polling";
import type { ApprovalOut } from "@/lib/api/types";
import { formatDateTime, formatRelative } from "@/lib/format";

type Pending = { approval: ApprovalOut; decision: "approve" | "reject" } | null;

/** Pending approvals. The server enforces who may decide (RBAC, requester != approver); the UI only relays the result. */
export function ApprovalsTab({ onChanged }: { onChanged: () => void }) {
  const { toast } = useToast();
  const q = usePolling((s) => api.security.approvals({ status: "pending", limit: 50 }, s), { intervalMs: 15_000 });
  const [pending, setPending] = useState<Pending>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const close = () => { setPending(null); setNote(""); setFormError(null); };

  const submit = async () => {
    if (!pending) return;
    setSaving(true);
    setFormError(null);
    try {
      await api.security.decide(pending.approval.id, { decision: pending.decision, note: note.trim() || null });
      toast(pending.decision === "approve" ? "Approval granted." : "Approval rejected.", "ok");
      close();
      onChanged();
      await q.refetch();
    } catch (e) {
      // 403 covers missing permission and self-approval; surface the server's reason verbatim.
      setFormError(describeError(e));
    } finally {
      setSaving(false);
    }
  };

  if (q.loading && !q.data) return <LoadingState label="Loading approvals" lines={3} />;
  if (q.error && !q.data) {
    if (isApiError(q.error) && q.error.status === 403) return <EmptyState title="Your role cannot view approvals" description="Ask an administrator for the security approvals permission." />;
    return <ErrorState title="Approvals unavailable" message={describeError(q.error)} onRetry={() => void q.refetch()} />;
  }
  const items = q.data?.items ?? [];
  return (
    <div className="space-y-3">
      {q.error != null && <ErrorState title="Could not refresh approvals" message={describeError(q.error)} onRetry={() => void q.refetch()} />}
      {items.length === 0 ? (
        <EmptyState title="No approvals waiting" description="Actions that need a human decision appear here. Each approval is bound to one exact action and is single use." />
      ) : (
        <ul className="space-y-3">
          {items.map((a) => (
            <li key={a.id} className="rounded-(--radius-card) border border-line p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="break-all font-mono text-sm">{a.action}</span>
                <Badge tone={a.risk_level === "high" || a.risk_level === "critical" ? "danger" : "warm"}>{a.risk_level} risk</Badge>
              </div>
              {a.resource && <p className="mt-1 break-all text-sm text-muted">Resource: {a.resource}</p>}
              <p className="mt-1 text-xs text-muted">
                Requested {formatRelative(a.created_at)} · expires {formatDateTime(a.expires_at)}
              </p>
              {Object.keys(a.context).length > 0 && (
                <details className="mt-2">
                  <summary className="cursor-pointer text-xs text-accent">Exact action context</summary>
                  <pre className="mt-2 max-h-48 overflow-auto rounded-md bg-white/4 p-3 text-xs">{JSON.stringify(a.context, null, 2)}</pre>
                </details>
              )}
              <div className="mt-3 flex gap-2">
                <Button size="sm" variant="primary" onClick={() => setPending({ approval: a, decision: "approve" })}>Approve<span className="sr-only"> {a.action}</span></Button>
                <Button size="sm" variant="danger" onClick={() => setPending({ approval: a, decision: "reject" })}>Reject<span className="sr-only"> {a.action}</span></Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={pending !== null}
        onClose={close}
        title={pending?.decision === "approve" ? "Approve this action?" : "Reject this action?"}
        description={pending ? `${pending.approval.action}${pending.approval.resource ? ` on ${pending.approval.resource}` : ""} (${pending.approval.risk_level} risk)` : undefined}
        footer={
          <>
            <Button onClick={close} disabled={saving}>Cancel</Button>
            <Button variant={pending?.decision === "reject" ? "danger" : "primary"} loading={saving} onClick={() => void submit()}>
              {pending?.decision === "approve" ? "Approve" : "Reject"}
            </Button>
          </>
        }
      >
        <Field label="Note (optional)" error={formError}>
          {(p) => <Textarea {...p} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}
        </Field>
      </Dialog>
    </div>
  );
}
