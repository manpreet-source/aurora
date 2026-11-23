"use client";
import { useState } from "react";
import { Badge, Button, Dialog, EmptyState, Field, Input, LoadingState } from "@/components/ui";
import { learningApi, toErrorInfo, type ErrorInfo } from "./api";
import { LoadError } from "./Shared";
import type { Cadence, JobCreate, JobOut, WorkflowDefOut } from "./types";
import { useLoad } from "./use-load";
import { fmtCost, fmtDuration, fmtTime, humanize, intOrNull, runTone, scheduleText, WEEKDAYS } from "./util";

const CADENCES: Cadence[] = ["manual", "interval", "daily", "weekly", "monthly"];
const sel = "h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text";

export function CreateJobDialog({ open, onClose, workflows, onCreated }: { open: boolean; onClose: () => void; workflows: WorkflowDefOut[]; onCreated: () => void }) {
  const usable = workflows.filter((w) => w.available);
  const [name, setName] = useState("");
  const [workflow, setWorkflow] = useState("");
  const [cadence, setCadence] = useState<Cadence>("daily");
  const [interval, setIntervalMin] = useState("60");
  const [hour, setHour] = useState("2");
  const [weekday, setWeekday] = useState("0");
  const [dom, setDom] = useState("1");
  const [maxRuns, setMaxRuns] = useState("");
  const [maxCost, setMaxCost] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ErrorInfo | null>(null);
  const [fieldErr, setFieldErr] = useState<string | null>(null);

  const chosen = workflow || usable[0]?.key || "";

  async function submit() {
    setFieldErr(null);
    if (!name.trim()) return setFieldErr("Name is required.");
    if (!chosen) return setFieldErr("No available workflow to schedule.");
    const body: JobCreate = { name: name.trim(), workflow: chosen, cadence };
    if (cadence === "interval") {
      const n = intOrNull(interval);
      if (!n || n < 1) return setFieldErr("Interval must be a whole number of minutes, at least 1.");
      body.interval_minutes = n;
    }
    const h = intOrNull(hour);
    if (h === null || h > 23) return setFieldErr("Hour must be 0-23 (UTC).");
    body.hour_utc = h;
    if (cadence === "weekly") body.weekday = Number(weekday);
    if (cadence === "monthly") {
      const d = intOrNull(dom);
      if (!d || d < 1 || d > 28) return setFieldErr("Day of month must be 1-28.");
      body.day_of_month = d;
    }
    const runs = maxRuns.trim() ? intOrNull(maxRuns) : null;
    if (maxRuns.trim() && (!runs || runs < 1)) return setFieldErr("Max runs per day must be at least 1.");
    const cost = maxCost.trim() ? Number(maxCost) : null;
    if (cost !== null && (!Number.isFinite(cost) || cost < 0)) return setFieldErr("Max cost must be a non-negative number.");
    if (runs !== null || cost !== null) body.budget = { max_runs_per_day: runs, max_cost_usd_per_run: cost };
    setBusy(true);
    setErr(null);
    try {
      await learningApi.createJob(body);
      onCreated();
      onClose();
      setName("");
    } catch (e) {
      setErr(toErrorInfo(e));
    } finally {
      setBusy(false);
    }
  }

  const def = usable.find((w) => w.key === chosen);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Schedule a learning job"
      description="The scheduler only decides when to submit; the job executes through the task engine."
      footer={<>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={busy} onClick={submit}>Create job</Button>
      </>}
    >
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        {usable.length === 0 && <p className="text-sm text-warm">No workflow is currently available, so a job cannot be created.</p>}
        <Field label="Name" error={fieldErr && fieldErr.startsWith("Name") ? fieldErr : null}>
          {(p) => <Input {...p} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <Field label="Workflow" hint={def?.description}>
          {(p) => (
            <select {...p} className={sel} value={chosen} onChange={(e) => setWorkflow(e.target.value)}>
              {usable.map((w) => <option key={w.key} value={w.key}>{w.label}</option>)}
            </select>
          )}
        </Field>
        <Field label="Cadence">
          {(p) => (
            <select {...p} className={sel} value={cadence} onChange={(e) => setCadence(e.target.value as Cadence)}>
              {CADENCES.map((c) => <option key={c} value={c}>{humanize(c)}</option>)}
            </select>
          )}
        </Field>
        {cadence === "interval" && (
          <Field label="Every (minutes)">{(p) => <Input {...p} inputMode="numeric" value={interval} onChange={(e) => setIntervalMin(e.target.value)} />}</Field>
        )}
        {cadence === "weekly" && (
          <Field label="Weekday">
            {(p) => <select {...p} className={sel} value={weekday} onChange={(e) => setWeekday(e.target.value)}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>}
          </Field>
        )}
        {cadence === "monthly" && (
          <Field label="Day of month (1-28)">{(p) => <Input {...p} inputMode="numeric" value={dom} onChange={(e) => setDom(e.target.value)} />}</Field>
        )}
        {cadence !== "manual" && cadence !== "interval" && (
          <Field label="Hour (UTC, 0-23)">{(p) => <Input {...p} inputMode="numeric" value={hour} onChange={(e) => setHour(e.target.value)} />}</Field>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Max runs per day" hint="Optional">{(p) => <Input {...p} inputMode="numeric" value={maxRuns} onChange={(e) => setMaxRuns(e.target.value)} />}</Field>
          <Field label="Max cost per run (USD)" hint="Optional">{(p) => <Input {...p} inputMode="decimal" value={maxCost} onChange={(e) => setMaxCost(e.target.value)} />}</Field>
        </div>
        {fieldErr && !fieldErr.startsWith("Name") && <p role="alert" className="text-xs text-danger">{fieldErr}</p>}
        {err && <p role="alert" className="text-xs text-danger">{err.message}{err.requestId ? ` (request id ${err.requestId})` : ""}</p>}
        <button type="submit" hidden aria-hidden tabIndex={-1} />
      </form>
    </Dialog>
  );
}

export function InspectJobDialog({ job, onClose }: { job: JobOut | null; onClose: () => void }) {
  return (
    <Dialog open={job !== null} onClose={onClose} title={job?.name ?? "Job"} description={job ? `${job.workflow} · ${scheduleText(job)}` : undefined} footer={<Button onClick={onClose}>Close</Button>}>
      {job && <InspectBody job={job} />}
    </Dialog>
  );
}

function InspectBody({ job }: { job: JobOut }) {
  const { data, error, loading, reload } = useLoad((s) => learningApi.jobRuns(job.id, s), [job.id]);
  return (
    <div className="space-y-4 text-sm">
      <dl className="grid grid-cols-2 gap-3 text-xs">
        <div><dt className="text-muted">Status</dt><dd>{humanize(job.status)}</dd></div>
        <div><dt className="text-muted">Consecutive failures</dt><dd className="tabular-nums">{job.consecutive_failures}</dd></div>
        <div><dt className="text-muted">Next run</dt><dd>{fmtTime(job.next_run_at)}</dd></div>
        <div><dt className="text-muted">Last run</dt><dd>{fmtTime(job.last_run_at)}</dd></div>
        <div><dt className="text-muted">Retries / backoff</dt><dd>{job.failure_policy.max_retries} / {job.failure_policy.backoff_seconds}s</dd></div>
        <div><dt className="text-muted">Auto-pause after</dt><dd>{job.failure_policy.pause_after_consecutive_failures} failures</dd></div>
        <div><dt className="text-muted">Max runs/day</dt><dd>{job.budget.max_runs_per_day ?? "no limit"}</dd></div>
        <div><dt className="text-muted">Max cost/run</dt><dd>{job.budget.max_cost_usd_per_run === null ? "no limit" : fmtCost(job.budget.max_cost_usd_per_run)}</dd></div>
      </dl>
      <div>
        <h3 className="mb-2 text-xs font-medium text-muted">Parameters</h3>
        <pre className="max-h-32 overflow-auto rounded-lg border border-line bg-bg p-2 font-mono text-xs">{JSON.stringify(job.params, null, 2)}</pre>
      </div>
      <div>
        <h3 className="mb-2 text-xs font-medium text-muted">Recent runs</h3>
        {loading && <LoadingState label="Loading runs" lines={2} />}
        {error && <LoadError error={error} onRetry={reload} what="run history" />}
        {data && data.items.length === 0 && <EmptyState title="No runs yet" description="This job has not been executed." />}
        {data && data.items.length > 0 && (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {data.items.map((r) => (
              <li key={r.id} className="space-y-1 px-3 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={runTone(r.status)}>{humanize(r.status)}</Badge>
                  <span className="text-xs text-muted">{fmtTime(r.scheduled_for)} · {fmtDuration(r.started_at, r.finished_at)} · {fmtCost(r.cost_usd)}</span>
                </div>
                {r.error && <p className="break-words text-xs text-danger">{r.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
