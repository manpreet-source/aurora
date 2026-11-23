"use client";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { formatDateTime, formatRelative } from "@/lib/format";
import type { CircuitOut } from "@/lib/api/types";
import type { Resource } from "./api";
import { CircuitBadge, ErrBox } from "./shared";

export function CircuitsPanel({ res }: { res: Resource<CircuitOut[]> }) {
  if (res.loading && !res.data) return <LoadingState label="Loading circuit breakers" lines={3} />;
  if (res.error && !res.data) return <ErrBox error={res.error} onRetry={res.reload} />;
  const items = res.data ?? [];
  return (
    <div className="space-y-4">
      {res.error && <ErrBox error={res.error} title="Refresh failed" onRetry={res.reload} />}
      <div className="flex items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-muted">A provider opens its circuit after 3 consecutive failures, is skipped for 30 seconds, then gets a single probe request.</p>
        <Button size="sm" loading={res.loading} onClick={res.reload}>Refresh</Button>
      </div>
      {items.length === 0 ? (
        <EmptyState title="No circuit state yet" description="Circuits appear once providers exist and have served requests." />
      ) : (
        <Table caption="Provider circuit breakers">
          <THead><tr><Th>Provider</Th><Th>State</Th><Th className="text-right">Consecutive failures</Th><Th>Opened</Th><Th>Next probe</Th><Th>Last error</Th></tr></THead>
          <TBody>
            {items.map((c) => (
              <Tr key={c.provider_id}>
                <Td className="font-medium">{c.provider_name}</Td>
                <Td><CircuitBadge state={c.state} /></Td>
                <Td className="text-right tabular-nums">{c.consecutive_failures}</Td>
                <Td title={formatDateTime(c.opened_at)}>{c.opened_at ? formatRelative(c.opened_at) : "not open"}</Td>
                <Td>{c.next_probe_at ? formatDateTime(c.next_probe_at) : "none"}</Td>
                <Td className="max-w-xs break-words text-xs text-muted">{c.last_error ?? "none"}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </div>
  );
}
