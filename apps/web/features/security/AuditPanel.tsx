"use client";
import { useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/lib/format";
import type { AuditVerifyOut } from "@/lib/api/types";
import { securityApi, toErr, usePaged } from "./api";
import { ErrBox, LoadMore, mono, Select } from "./shared";

const OUTCOMES = [["", "Any"], ["success", "Success"], ["failure", "Failure"], ["denied", "Denied"]] as const;
const tone = (o: string): BadgeTone => (o === "success" ? "ok" : o === "denied" ? "warm" : "danger");

export function AuditPanel() {
  const [action, setAction] = useState("");
  const [applied, setApplied] = useState("");
  const [outcome, setOutcome] = useState("");
  const p = usePaged((c, s) => securityApi.audit({ action: applied.trim() || undefined, outcome: outcome || undefined, cursor: c }, s), `audit:${applied}:${outcome}`);
  const { toast } = useToast();
  const [verify, setVerify] = useState<AuditVerifyOut | null>(null);
  const [busy, setBusy] = useState(false);

  async function runVerify() {
    setBusy(true);
    try { setVerify(await securityApi.verifyAudit()); }
    catch (e) { setVerify(null); toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Audit chain" description="Each event hashes the previous one. Verification recomputes the whole tenant chain on the server." actions={<Button size="sm" variant="primary" onClick={runVerify} loading={busy}>Verify chain</Button>} />
        {verify ? (
          <div role="status" className="space-y-1 text-sm">
            <Badge tone={verify.valid ? "ok" : "danger"}>{verify.valid ? "chain valid" : "chain broken"}</Badge>
            <p className="text-muted">{verify.checked} events checked{verify.first_broken_seq != null && <>; first break at sequence <span className="text-danger">{verify.first_broken_seq}</span></>}.</p>
            <p className={`${mono} text-muted`}>head {verify.head_hash}</p>
          </div>
        ) : <p className="text-sm text-muted">Not verified in this session.</p>}
      </Card>
      <Card>
        <CardHeader title="Audit log" description="Newest first. Append-only; events cannot be edited or deleted." />
        <form onSubmit={(e) => { e.preventDefault(); setApplied(action); }} className="mb-4 grid gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-end">
          <Field label="Action (exact, e.g. security.stop.engage)">{(f) => <Input {...f} value={action} onChange={(e) => setAction(e.target.value)} />}</Field>
          <Select label="Outcome" value={outcome} onChange={setOutcome} options={OUTCOMES} />
          <Button type="submit">Apply</Button>
        </form>
        {p.loading && p.items.length === 0 ? <LoadingState label="Loading audit events" lines={5} /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
          p.items.length === 0 ? <EmptyState title="No audit events" description="No events match these filters." /> : (
          <>
            <Table caption="Audit events">
              <THead><Tr><Th>Seq</Th><Th>When</Th><Th>Action</Th><Th>Resource</Th><Th>Outcome</Th><Th>Details</Th></Tr></THead>
              <TBody>
                {p.items.map((e) => (
                  <Tr key={e.id}>
                    <Td className="tabular-nums">{e.seq}</Td>
                    <Td className="whitespace-nowrap">{formatDateTime(e.ts)}</Td>
                    <Td className="font-mono text-xs">{e.action}<div className="text-muted">{e.actor_id ? `actor ${e.actor_id.slice(0, 8)}` : "system"}</div></Td>
                    <Td className={mono}>{e.resource_type ?? "-"}{e.resource_id ? `:${e.resource_id}` : ""}</Td>
                    <Td><Badge tone={tone(e.outcome)}>{e.outcome}</Badge></Td>
                    <Td>
                      <details className="text-xs text-muted"><summary className="cursor-pointer">View</summary>
                        <pre className={`${mono} mt-1 max-w-sm whitespace-pre-wrap`}>{JSON.stringify(e.details, null, 2)}</pre>
                        <p className={`${mono} mt-1`}>request {e.request_id ?? "-"}</p><p className={mono}>hash {e.hash}</p><p className={mono}>prev {e.prev_hash}</p></details>
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
            <LoadMore p={p} />
          </>
        )}
        {p.error && p.items.length > 0 && <div className="mt-3"><ErrBox error={p.error} onRetry={p.reload} /></div>}
      </Card>
    </div>
  );
}
