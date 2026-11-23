"use client";
import Link from "next/link";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/lib/format";
import { isApiError } from "@/lib/api/errors";
import { parseJsonObject, roboticsApi, toErr, usePaged, useLoad, type AdapterOut, type CommandOut, type DeviceOut, type Params } from "./api";
import { AvailabilityBadge, ErrBox, Json, mono, Select, StatusBadge } from "./shared";

const FILTERS = [["", "All"], ["pending_approval", "Awaiting approval"], ["executed", "Executed"], ["rejected", "Rejected"], ["failed", "Failed"], ["unavailable", "Unavailable"]] as const;

export function ControlPanel({ device, adapter, canActuate }: { device: DeviceOut | null; adapter: AdapterOut | undefined; canActuate: boolean }) {
  if (!device) {
    return <EmptyState title="No device selected" description="Pick a device in the Devices tab to see its state, issue commands and read its command log." />;
  }
  return <DeviceControl key={device.id} device={device} adapter={adapter} canActuate={canActuate} />;
}

function DeviceControl({ device, adapter, canActuate }: { device: DeviceOut; adapter: AdapterOut | undefined; canActuate: boolean }) {
  const { toast } = useToast();
  const state = useLoad((s) => roboticsApi.state(device.id, s), `state:${device.id}`);
  const [filter, setFilter] = useState("");
  const log = usePaged((c, s) => roboticsApi.commands(device.id, { status: filter || undefined, cursor: c }, s), `cmds:${device.id}:${filter}`);
  const actions = adapter?.supported_actions ?? [];
  const [action, setAction] = useState("");
  const [paramsText, setParamsText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ approvalId: string | null; text: string } | null>(null);
  const actionName = action || actions[0] || "";
  const blocked = device.availability === "unavailable";

  async function send(a: string, params: Params, approvalId?: string) {
    setBusy(true); setNotice(null);
    try {
      const c = await roboticsApi.command(device.id, { action: a, params, approval_id: approvalId ?? null });
      if (c.status === "pending_approval") setNotice({ approvalId: c.approval_id, text: "Command logged and waiting for human approval." });
      else toast(c.status === "executed" ? (c.simulated ? "Executed in simulation. No physical robot moved." : "Command executed.") : `Command ${c.status}.`, c.status === "executed" ? "ok" : "error");
      log.reload(); state.reload();
    } catch (e) {
      if (isApiError(e) && e.code === "approval_required") {
        const id = (e.details as { approval_id?: string } | null)?.approval_id ?? null;
        setNotice({ approvalId: id, text: "Every actuation is high risk. An approval was requested; someone other than you must approve it before the command can run." });
        log.reload();
      } else toast(toErr(e).message, "error");
    } finally { setBusy(false); }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const parsed = parseJsonObject(paramsText);
    if ("error" in parsed) { setErr(parsed.error); return; }
    setErr(null);
    void send(actionName, parsed.value);
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title={device.name} description={`Adapter ${device.adapter}`} actions={<AvailabilityBadge value={device.availability} />} />
          {device.simulated && <p className="mb-3 rounded-lg border border-warm/30 bg-warm/5 p-3 text-sm text-warm">Simulation only. Commands change a software model, not a physical robot.</p>}
          <h3 className="mb-2 text-xs font-medium text-muted">Current state</h3>
          {state.loading ? <LoadingState label="Loading state" lines={2} /> : state.error ? <ErrBox error={state.error} onRetry={state.reload} /> :
            <Json value={state.data ?? device.state} />}
          <div className="mt-3"><Button size="sm" onClick={state.reload}>Refresh state</Button></div>
        </Card>
        <Card>
          <CardHeader title="Issue command" description="Limits are checked first, then a human approval bound to this exact device, action and parameters is required." />
          {!canActuate ? <p className="text-sm text-muted">Issuing commands needs the robotics:actuate permission.</p> : blocked ? (
            <p className="text-sm text-muted"><span className="font-medium text-warm">Unavailable. </span>This device&apos;s adapter has no driver or hardware here, so commands cannot run.</p>
          ) : (
            <form onSubmit={submit} className="space-y-4">
              {actions.length ? (
                <Select label="Action" value={actionName} onChange={setAction} options={actions.map((a) => [a, a] as const)} />
              ) : (
                <Field label="Action">{(f) => <Input {...f} required maxLength={60} value={action} onChange={(e) => setAction(e.target.value)} />}</Field>
              )}
              <Field label="Parameters (JSON object)" hint='Example: {"joint": 1, "angle": 0.4}' error={err}>
                {(f) => <Textarea {...f} className="font-mono" value={paramsText} onChange={(e) => setParamsText(e.target.value)} />}
              </Field>
              <Button type="submit" variant="primary" loading={busy} disabled={!actionName.trim()}>Request command</Button>
            </form>
          )}
          {notice && (
            <div role="status" className="mt-4 rounded-lg border border-warm/30 bg-warm/5 p-3 text-sm">
              <p className="text-warm">{notice.text}</p>
              {notice.approvalId && <p className="mt-1 text-xs text-muted">Approval id <span className="font-mono">{notice.approvalId}</span></p>}
              <p className="mt-2 text-xs text-muted">After it is approved in <Link href="/security" className="text-accent underline">Security</Link>, press Run approved on the log entry below.</p>
            </div>
          )}
        </Card>
      </div>
      <Card>
        <CardHeader title="Command log" description="Every command is recorded, including rejected and waiting ones."
          actions={<Select label="Status" value={filter} onChange={setFilter} options={FILTERS} />} />
        {log.loading && log.items.length === 0 ? <LoadingState label="Loading command log" /> : log.error && log.items.length === 0 ? <ErrBox error={log.error} onRetry={log.reload} /> :
          log.items.length === 0 ? <EmptyState title={filter ? "No commands with this status" : "No commands yet"} description="Commands you issue to this device appear here." /> : (
          <>
            <Table caption={`Command log for ${device.name}`}>
              <THead><Tr><Th>When</Th><Th>Action</Th><Th>Status</Th><Th>Outcome</Th><Th>Next</Th></Tr></THead>
              <TBody>
                {log.items.map((c) => <CommandRow key={c.id} c={c} busy={busy} canActuate={canActuate} onRun={() => send(c.action, c.params, c.approval_id ?? undefined)} />)}
              </TBody>
            </Table>
            {log.hasMore && <div className="mt-3 flex justify-center"><Button loading={log.loadingMore} onClick={log.more}>Load more</Button></div>}
          </>
        )}
      </Card>
    </div>
  );
}

function CommandRow({ c, busy, canActuate, onRun }: { c: CommandOut; busy: boolean; canActuate: boolean; onRun: () => void }) {
  return (
    <Tr>
      <Td className="whitespace-nowrap text-xs text-muted">{formatDateTime(c.created_at)}</Td>
      <Td>
        <div className="font-mono text-sm">{c.action}</div>
        <div className="font-mono text-xs text-muted">{JSON.stringify(c.params)}</div>
        <Badge tone="warm" className="mt-1">{c.risk_level} risk</Badge>
      </Td>
      <Td><StatusBadge status={c.status} simulated={c.simulated} /></Td>
      <Td className="max-w-xs">
        {c.error && <p className="text-xs text-danger">{c.error}</p>}
        {c.result && <p className="font-mono text-xs text-muted">{JSON.stringify(c.result)}</p>}
        {c.approval_id && <p className={`${mono} text-muted`}>approval {c.approval_id}</p>}
        {!c.error && !c.result && !c.approval_id && <span className="text-xs text-muted">None</span>}
      </Td>
      <Td>
        {c.status === "pending_approval" && c.approval_id && canActuate
          ? <Button size="sm" loading={busy} onClick={onRun} aria-label={`Run approved command ${c.action}`}>Run approved</Button>
          : <span className="text-xs text-muted">-</span>}
      </Td>
    </Tr>
  );
}
