"use client";
import { useState } from "react";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/lib/api/endpoints";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import type { IntegrationOut, IntegrationStatus, IntegrationTestOut } from "@/lib/api/types";
import { formatRelative } from "@/lib/format";
import { Async, can, errMessage } from "./shared";

const tone: Record<IntegrationStatus, BadgeTone> = { connected: "ok", degraded: "warm", error: "danger", not_configured: "neutral", unavailable: "neutral", planned: "neutral" };

function Row({ i, canTest }: { i: IntegrationOut; canTest: boolean }) {
  const { toast } = useToast();
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<IntegrationTestOut | null>(null);
  async function test() {
    setBusy(true);
    try {
      const r = await api.integrations.test(i.key);
      setRes(r);
      toast(`${i.name}: ${r.status.replace("_", " ")}`, r.ok ? "ok" : "info");
    } catch (e) {
      toast(`Test failed: ${errMessage(e)}`, "error");
    } finally {
      setBusy(false);
    }
  }
  const status = res?.status ?? i.status;
  const detail = res?.detail ?? i.detail;
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">{i.name}<Badge tone={tone[status]}>{status.replace("_", " ")}</Badge><span className="text-xs font-normal text-muted">{i.category}</span></p>
        <p className="mt-0.5 text-sm text-muted">{detail}</p>
        {res && <p className="mt-0.5 text-xs text-muted tabular-nums">tested just now{res.latency_ms != null ? ` · ${res.latency_ms.toFixed(0)} ms` : ""}</p>}
        {!res && i.last_checked_at && <p className="mt-0.5 text-xs text-muted">checked {formatRelative(i.last_checked_at)}</p>}
      </div>
      {i.testable && canTest ? <Button size="sm" loading={busy} onClick={() => void test()}>Run test</Button> : !i.testable && <span className="text-xs text-muted">not testable</span>}
    </li>
  );
}

export function IntegrationsPanel({ perms }: { perms: string[] }) {
  const q = useApiQuery((s) => api.integrations.list(s), []);
  return (
    <Card>
      <CardHeader title="Integrations" description="Each status comes from a live probe. Missing infrastructure is reported as unavailable, never assumed." />
      <Async q={q} label="Integrations">
        {(items) => items.length === 0 ? <EmptyState title="No integrations reported" /> : (
          <ul className="divide-y divide-line">{items.map((i) => <Row key={i.key} i={i} canTest={can(perms, "integrations:test")} />)}</ul>
        )}
      </Async>
    </Card>
  );
}
