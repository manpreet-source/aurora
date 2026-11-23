"use client";
import { Badge } from "@/components/ui/Badge";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { roboticsApi, useLoad } from "./api";
import { AvailabilityBadge, ErrBox } from "./shared";

export function AdaptersPanel() {
  const a = useLoad((s) => roboticsApi.adapters(s), "adapters");
  return (
    <Card>
      <CardHeader title="Adapters" description="Real hardware adapters report unavailable unless a driver and device exist; the simulated adapter is labelled as a simulation." />
      {a.loading ? <LoadingState label="Loading adapters" /> : a.error ? <ErrBox error={a.error} onRetry={a.reload} /> :
        !a.data?.length ? <EmptyState title="No adapters registered" description="The server reports no robotics adapters." /> : (
        <ul className="grid gap-3 md:grid-cols-2">
          {a.data.map((x) => (
            <li key={x.name} className="rounded-lg border border-line p-4">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-mono text-sm font-semibold">{x.name}</h3>
                <Badge>{x.kind}</Badge>
                <AvailabilityBadge value={x.availability} />
              </div>
              <p className="mt-2 text-sm text-muted">{x.description}</p>
              {x.detail && <p className="mt-1 text-xs text-muted">{x.detail}</p>}
              <p className="mt-3 text-xs text-muted">Supported actions</p>
              {x.supported_actions.length ? (
                <ul className="mt-1 flex flex-wrap gap-1">{x.supported_actions.map((s) => <li key={s}><Badge>{s}</Badge></li>)}</ul>
              ) : <p className="text-xs text-muted">None.</p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
