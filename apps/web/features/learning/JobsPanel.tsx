"use client";
import { useState } from "react";
import { Badge, Button, Dialog, EmptyState, LoadingState, Table, TBody, Td, Th, THead, Tr, useToast } from "@/components/ui";
import { learningApi, toErrorInfo } from "./api";
import { CreateJobDialog, InspectJobDialog } from "./JobDialogs";
import { LoadError } from "./Shared";
import type { JobOut, WorkflowDefOut } from "./types";
import { useLoad } from "./use-load";
import { fmtTime, humanize, jobTone, runTone, scheduleText } from "./util";

export function JobsPanel({ workflows, canManage, canRun, onChanged }: { workflows: WorkflowDefOut[]; canManage: boolean; canRun: boolean; onChanged: () => void }) {
  const { data, error, loading, reload } = useLoad((s) => learningApi.jobs(s), []);
  const toast = useToast();
  const [creating, setCreating] = useState(false);
  const [inspect, setInspect] = useState<JobOut | null>(null);
  const [confirmDel, setConfirmDel] = useState<JobOut | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function act(job: JobOut, label: string, fn: () => Promise<unknown>) {
    setBusyId(job.id);
    try {
      await fn();
      toast.toast(`${label}: ${job.name}`, "ok");
      reload();
      onChanged();
    } catch (e) {
      const i = toErrorInfo(e);
      toast.toast(`${label} failed: ${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section aria-labelledby="jobs-h" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="jobs-h" className="text-sm font-semibold">Scheduled jobs</h2>
        <Button variant="primary" size="sm" disabled={!canManage} title={canManage ? undefined : "Requires learning:manage"} onClick={() => setCreating(true)}>New job</Button>
      </div>
      {loading && <LoadingState label="Loading jobs" />}
      {error && <LoadError error={error} onRetry={reload} what="jobs" />}
      {data && data.length === 0 && (
        <EmptyState title="No learning jobs scheduled" description="Nothing is learning on a schedule yet. Create a job from an available workflow to start daily, weekly or monthly runs." />
      )}
      {data && data.length > 0 && (
        <Table caption="Learning jobs">
          <THead><tr><Th>Job</Th><Th>Schedule</Th><Th>Status</Th><Th>Next run</Th><Th>Last run</Th><Th><span className="sr-only">Actions</span></Th></tr></THead>
          <TBody>
            {data.map((j) => (
              <Tr key={j.id}>
                <Td><p className="font-medium">{j.name}</p><p className="font-mono text-xs text-muted">{j.workflow}</p></Td>
                <Td className="text-muted">{scheduleText(j)}</Td>
                <Td><Badge tone={jobTone(j.status)}>{humanize(j.status)}</Badge>{j.consecutive_failures > 0 && <p className="mt-1 text-xs text-warm">{j.consecutive_failures} consecutive failures</p>}</Td>
                <Td className="whitespace-nowrap text-muted">{fmtTime(j.next_run_at)}</Td>
                <Td className="whitespace-nowrap text-muted">{fmtTime(j.last_run_at)}{j.last_status && <> <Badge tone={runTone(j.last_status)}>{humanize(j.last_status)}</Badge></>}</Td>
                <Td>
                  <div className="flex flex-wrap justify-end gap-1.5">
                    <Button size="sm" variant="ghost" aria-label={`Inspect ${j.name}`} onClick={() => setInspect(j)}>Inspect</Button>
                    {j.status === "active" ? (
                      <Button size="sm" disabled={!canManage || busyId === j.id} aria-label={`Pause ${j.name}`} onClick={() => act(j, "Paused", () => learningApi.pause(j.id))}>Pause</Button>
                    ) : (
                      <Button size="sm" disabled={!canManage || busyId === j.id} aria-label={`Resume ${j.name}`} onClick={() => act(j, "Resumed", () => learningApi.resume(j.id))}>Resume</Button>
                    )}
                    <Button size="sm" disabled={!canRun || busyId === j.id} aria-label={`Run ${j.name} now`} onClick={() => act(j, "Run submitted", () => learningApi.runNow(j.id))}>Run now</Button>
                    <Button size="sm" variant="danger" disabled={!canManage || busyId === j.id} aria-label={`Delete ${j.name}`} onClick={() => setConfirmDel(j)}>Delete</Button>
                  </div>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <CreateJobDialog open={creating} onClose={() => setCreating(false)} workflows={workflows} onCreated={() => { reload(); onChanged(); }} />
      <InspectJobDialog job={inspect} onClose={() => setInspect(null)} />
      <Dialog
        open={confirmDel !== null}
        onClose={() => setConfirmDel(null)}
        title="Delete this job?"
        description={confirmDel ? `"${confirmDel.name}" will stop running. Its run history is kept.` : undefined}
        footer={<>
          <Button onClick={() => setConfirmDel(null)}>Cancel</Button>
          <Button variant="danger" onClick={() => { const j = confirmDel; setConfirmDel(null); if (j) void act(j, "Deleted", () => learningApi.remove(j.id)); }}>Delete job</Button>
        </>}
      />
    </section>
  );
}
