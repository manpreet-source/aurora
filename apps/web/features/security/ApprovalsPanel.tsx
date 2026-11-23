"use client";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime, formatRelative } from "@/lib/format";
import type { ApprovalOut } from "@/lib/api/types";
import { securityApi, toErr, usePaged } from "./api";
import { ApprovalBadge, ErrBox, LoadMore, mono, RiskBadge, Select } from "./shared";

const FILTERS = [["pending", "Pending"], ["", "All"], ["approved", "Approved"], ["rejected", "Rejected"], ["expired", "Expired"], ["consumed", "Consumed"]] as const;

export function ApprovalsPanel({ canApprove, userId }: { canApprove: boolean; userId: string | null }) {
  const [status, setStatus] = useState("pending");
  const p = usePaged((c, s) => securityApi.approvals({ status, cursor: c }, s), `approvals:${status}`);
  const { toast } = useToast();
  const [target, setTarget] = useState<{ a: ApprovalOut; decision: "approve" | "reject" } | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!target) return;
    setBusy(true);
    try {
      await securityApi.decide(target.a.id, { decision: target.decision, note: note.trim() || null });
      toast(target.decision === "approve" ? "Approved." : "Rejected.", "ok");
      setTarget(null); setNote(""); p.reload();
    } catch (e) { toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }

  return (
    <Card>
      <CardHeader
        title="Approvals queue"
        description="Approvals are single-use and expire after 24 hours. You cannot approve your own high or critical request."
        actions={<Select label="Status" value={status} onChange={setStatus} options={FILTERS} />}
      />
      {p.loading && p.items.length === 0 ? <LoadingState label="Loading approvals" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
        p.items.length === 0 ? <EmptyState title={status === "pending" ? "Nothing waiting for approval" : "No approvals match"} description="Requests appear here when a policy requires human approval." /> : (
        <>
          <Table caption="Approval requests">
            <THead><Tr><Th>Action</Th><Th>Risk</Th><Th>Status</Th><Th>Requested</Th><Th>Decision</Th></Tr></THead>
            <TBody>
              {p.items.map((a) => {
                const own = a.requested_by === userId;
                const selfBlocked = own && (a.risk_level === "high" || a.risk_level === "critical");
                return (
                  <Tr key={a.id}>
                    <Td><div className="font-mono text-xs">{a.action}</div>{a.resource && <div className="text-xs text-muted">{a.resource}</div>}
                      {Object.keys(a.context).length > 0 && (
                        <details className="mt-1 text-xs text-muted"><summary className="cursor-pointer">Context</summary><pre className={`${mono} mt-1 whitespace-pre-wrap`}>{JSON.stringify(a.context, null, 2)}</pre></details>)}</Td>
                    <Td><RiskBadge level={a.risk_level} /></Td>
                    <Td><ApprovalBadge s={a.status} />{a.decision_note && <div className="mt-1 max-w-xs text-xs text-muted">{a.decision_note}</div>}</Td>
                    <Td><div title={formatDateTime(a.created_at)}>{formatRelative(a.created_at)}</div><div className="text-xs text-muted">expires {formatRelative(a.expires_at)}</div></Td>
                    <Td>
                      {a.status === "pending" ? (
                        <div className="flex flex-col gap-1">
                          <div className="flex gap-2">
                            <Button size="sm" variant="primary" disabled={!canApprove || selfBlocked} onClick={() => setTarget({ a, decision: "approve" })}>Approve</Button>
                            <Button size="sm" variant="danger" disabled={!canApprove} onClick={() => setTarget({ a, decision: "reject" })}>Reject</Button>
                          </div>
                          {!canApprove ? <span className="text-xs text-muted">Requires security:approve</span> : selfBlocked && <span className="text-xs text-muted">Your own request: another approver needed</span>}
                        </div>
                      ) : <span className="text-xs text-muted">{a.decided_at ? `decided ${formatDateTime(a.decided_at)}` : "-"}</span>}
                    </Td>
                  </Tr>
                );
              })}
            </TBody>
          </Table>
          <LoadMore p={p} />
        </>
      )}
      {p.error && p.items.length > 0 && <div className="mt-3"><ErrBox error={p.error} onRetry={p.reload} /></div>}
      <Dialog
        open={target !== null} onClose={() => setTarget(null)}
        title={target?.decision === "approve" ? "Approve request" : "Reject request"}
        description={target ? `${target.a.action}${target.a.resource ? ` on ${target.a.resource}` : ""} (${target.a.risk_level} risk)` : undefined}
        footer={<><Button variant="ghost" onClick={() => setTarget(null)}>Cancel</Button>
          <Button variant={target?.decision === "approve" ? "primary" : "danger"} onClick={submit} loading={busy}>{target?.decision === "approve" ? "Approve" : "Reject"}</Button></>}
      >
        <Field label="Note (optional)">{(f) => <Textarea {...f} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </Dialog>
    </Card>
  );
}
