"use client";
import { useState } from "react";
import { Badge, Card, ErrorState, Tabs } from "@/components/ui";
import { learningApi } from "./api";
import { JobsPanel } from "./JobsPanel";
import { ReportsPanel } from "./ReportsPanel";
import { RunsPanel } from "./RunsPanel";
import { LoadError, Stat } from "./Shared";
import { SourcesPanel } from "./SourcesPanel";
import { useLoad } from "./use-load";
import { fmtTime } from "./util";

export function LearningView() {
  // ToastProvider is supplied by AppShell; a nested one would duplicate the "Notifications" landmark.
  return <Inner />;
}

function Inner() {
  const [tab, setTab] = useState("jobs");
  const me = useLoad((s) => learningApi.me(s), []);
  const sched = useLoad((s) => learningApi.scheduler(s), []);
  const wf = useLoad((s) => learningApi.workflows(s), []);
  const perms = new Set(me.data?.permissions ?? []);
  const has = (p: string) => perms.has(p) || perms.has("*");

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Continuous learning</h1>
        <p className="max-w-2xl text-sm text-muted">
          Scheduled jobs that scan sources, validate candidate knowledge and report what changed. Learning here updates retrieval memory and evaluation records. It does not change model weights.
        </p>
      </header>

      <Card>
        <h2 className="sr-only">Scheduler status</h2>
        {sched.loading && <p role="status" className="text-sm text-muted">Loading scheduler status…</p>}
        {sched.error && <LoadError error={sched.error} onRetry={sched.reload} what="scheduler status" />}
        {sched.data && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={sched.data.running ? "ok" : "warm"}>{sched.data.running ? "Scheduler running" : "Scheduler not running"}</Badge>
              {sched.data.resumable && <Badge>Resumes after restart</Badge>}
            </div>
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">
              <Stat label="Jobs" value={sched.data.jobs_total} />
              <Stat label="Active" value={sched.data.jobs_active} />
              <Stat label="Due now" value={sched.data.jobs_due} />
              <Stat label="Tick interval" value={`${sched.data.tick_seconds}s`} />
              <Stat label="Last tick" value={<span className="text-sm">{fmtTime(sched.data.last_tick_at)}</span>} />
            </dl>
            <p className="text-xs text-muted">{sched.data.note}</p>
          </div>
        )}
      </Card>

      {wf.error && <LoadError error={wf.error} onRetry={wf.reload} what="workflow definitions" />}
      {wf.data && wf.data.some((w) => !w.available) && (
        <ErrorState
          title="Some workflows are unavailable"
          message={wf.data.filter((w) => !w.available).map((w) => `${w.label}: ${w.unavailable_reason ?? "its module is not loaded"}`).join(" · ")}
        />
      )}

      <Tabs
        label="Learning sections"
        value={tab}
        onChange={setTab}
        items={[
          { id: "jobs", label: "Jobs", content: <JobsPanel workflows={wf.data ?? []} canManage={has("learning:manage")} canRun={has("learning:run")} onChanged={sched.reload} /> },
          { id: "runs", label: "Runs & usage", content: <RunsPanel /> },
          { id: "reports", label: "Reports", content: <ReportsPanel canRun={has("learning:run")} /> },
          { id: "sources", label: "Sources & validation", content: <SourcesPanel /> },
        ]}
      />
    </div>
  );
}
