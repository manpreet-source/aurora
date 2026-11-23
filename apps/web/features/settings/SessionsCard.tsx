"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import { formatDateTime, formatRelative } from "@/lib/format";
import { extApi, type SessionInfo } from "./extApi";
import { Async, errMessage } from "./shared";

/** Session table; used for own sessions here and for another user's sessions in the security incident panel. */
export function SessionTable({ rows, onRevoke, busyId }: { rows: SessionInfo[]; onRevoke?: (s: SessionInfo) => void; busyId?: string | null }) {
  const active = rows.filter((s) => !s.revoked);
  if (active.length === 0) return <EmptyState title="No active sessions" />;
  return (
    <Table caption="Sessions">
      <THead><Tr><Th>Device</Th><Th>IP</Th><Th>Last used</Th><Th>Expires</Th>{onRevoke && <Th><span className="sr-only">Actions</span></Th>}</Tr></THead>
      <TBody>
        {active.map((s) => (
          <Tr key={s.id}>
            <Td><span className="line-clamp-2 max-w-xs break-words text-xs">{s.user_agent ?? "unknown"}</span>{s.current && <Badge tone="accent" className="ml-1">this session</Badge>}</Td>
            <Td><span className="font-mono text-xs">{s.ip ?? "unknown"}</span></Td>
            <Td><span title={formatDateTime(s.last_used_at ?? s.created_at)}>{formatRelative(s.last_used_at ?? s.created_at)}</span></Td>
            <Td><span title={formatDateTime(s.expires_at)}>{formatRelative(s.expires_at)}</span></Td>
            {onRevoke && <Td>{s.current ? <span className="text-xs text-muted">Use sign out</span> : <Button size="sm" variant="danger" loading={busyId === s.id} onClick={() => onRevoke(s)}>Revoke</Button>}</Td>}
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}

export function SessionsCard() {
  const q = useApiQuery((s) => extApi.sessions(s), []);
  const { toast } = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  async function revoke(s: SessionInfo) {
    setBusy(s.id);
    try { await extApi.revokeSession(s.id); toast("Session revoked.", "ok"); await q.refetch(); }
    catch (e) { toast(errMessage(e), "error"); } finally { setBusy(null); }
  }
  return (
    <Card>
      <CardHeader title="Active sessions" description="Devices currently signed in to your account. Revoke any you do not recognise." actions={<Button size="sm" variant="ghost" onClick={() => void q.refetch()}>Refresh</Button>} />
      <Async q={q} label="Sessions">{(rows) => <SessionTable rows={rows} onRevoke={(s) => void revoke(s)} busyId={busy} />}</Async>
    </Card>
  );
}
