"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button } from "@/components/ui";
import type { ApprovalOut } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { chatApi, errorInfo } from "./api";

/** One approval, decided through the real endpoint. The backend (not this UI) enforces no-self-approval and RBAC. */
export function ApprovalCard({ approval, onDecided }: { approval: ApprovalOut; onDecided: (a: ApprovalOut) => void }) {
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const decide = async (decision: "approve" | "reject") => {
    setBusy(decision);
    setErr(null);
    try {
      onDecided(await chatApi.decide(approval.id, { decision }));
    } catch (e) {
      const i = errorInfo(e);
      setErr(`${i.message}${i.requestId ? ` (request ${i.requestId})` : ""}`);
    } finally {
      setBusy(null);
    }
  };
  const pending = approval.status === "pending";
  return (
    <li className="rounded-lg border border-warm/40 bg-warm/5 p-3 text-xs">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-medium text-text">{approval.action}</span>
        <Badge tone={approval.risk_level === "low" ? "neutral" : "warm"}>{approval.risk_level} risk</Badge>
        <Badge tone={pending ? "warm" : approval.status === "approved" ? "ok" : "neutral"}>{approval.status}</Badge>
        <span className="text-muted">expires {formatDateTime(approval.expires_at)}</span>
      </div>
      {approval.resource && <p className="mt-1 break-all text-muted">Resource: {approval.resource}</p>}
      <p className="mt-1 text-muted">An approval is bound to this exact action. Nothing runs until it is approved and the action is retried.</p>
      {pending && (
        <div className="mt-2 flex gap-2">
          <Button size="sm" variant="primary" loading={busy === "approve"} disabled={busy !== null} onClick={() => void decide("approve")}>
            Approve
          </Button>
          <Button size="sm" variant="danger" loading={busy === "reject"} disabled={busy !== null} onClick={() => void decide("reject")}>
            Reject
          </Button>
        </div>
      )}
      {err && <p role="alert" className="mt-2 text-danger">{err}</p>}
    </li>
  );
}

/** Pending approvals for this tenant, shown inline above the composer. Re-reads when `refreshKey` changes. */
export function PendingApprovals({ refreshKey }: { refreshKey: number }) {
  const [items, setItems] = useState<ApprovalOut[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setItems((await chatApi.pendingApprovals()).items);
      setNote(null);
    } catch (e) {
      setItems([]);
      setNote(`Pending approvals unavailable: ${errorInfo(e).message}`);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load, refreshKey]);
  if (note) return <p className="px-4 pb-2 text-[11px] text-muted">{note}</p>;
  if (!items || items.length === 0) return null;
  return (
    <section aria-label="Pending approvals" className="px-3 pb-2 sm:px-4">
      <h2 className="mb-1 text-xs font-semibold text-warm">Pending approvals ({items.length})</h2>
      <ul className="max-h-44 space-y-2 overflow-y-auto">
        {items.map((a) => (
          <ApprovalCard key={a.id} approval={a} onDecided={() => void load()} />
        ))}
      </ul>
    </section>
  );
}
