"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, LoadingState, UnavailableNote, useToast } from "@/components/ui";
import { usePolling } from "@/lib/api/hooks";
import { formatDateTime, formatDuration } from "@/lib/format";
import { innovationApi, toErrorInfo, type IdeaOut, type SandboxRunOut } from "./api";
import type { Me } from "./IdeaDetail";
import { ErrorBox, Yes } from "./parts";
import { GUARANTEE_LABELS, RUN_STATUS, formatBytes, has, shortId } from "./util";

export function RunsPanel({ idea, me, onUpdated }: { idea: IdeaOut; me: Me; onUpdated: (i: IdeaOut) => void }) {
  const [justRan, setJustRan] = useState<string | null>(null);
  const ids = [...idea.sandbox_run_ids].reverse();
  const canRead = has(me.perms, "sandbox:read");
  return (
    <div className="space-y-4">
      <Capabilities enabled={canRead} />
      <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
        {has(me.perms, "innovation:write") ? (
          <RunForm idea={idea} onRan={(run, i) => { setJustRan(run.id); onUpdated(i); }} />
        ) : (
          <Card><p className="text-sm text-muted">Your role does not include innovation:write, so prototype runs cannot be started.</p></Card>
        )}
        <section aria-label="Sandbox runs" className="space-y-3">
          {!canRead ? (
            <Card><UnavailableNote>Run details need sandbox:read, which your role does not include. The run ids are still listed: {ids.map(shortId).join(", ") || "none"}.</UnavailableNote></Card>
          ) : ids.length === 0 ? (
            <EmptyState title="No sandbox runs yet" description="Add a code artifact, then run it. Results, logs and analysis will appear here." />
          ) : (
            ids.map((id) => <RunCard key={id} id={id} defaultOpen={id === justRan || id === ids[0]} />)
          )}
        </section>
      </div>
    </div>
  );
}

function Capabilities({ enabled }: { enabled: boolean }) {
  const c = usePolling((s) => innovationApi.sandboxCapabilities(s), { deps: ["sandbox-caps"], enabled });
  if (!enabled) return null;
  return (
    <Card>
      <CardHeader title="What the sandbox does and does not guarantee" />
      {c.loading && !c.data ? (
        <LoadingState label="Loading sandbox capabilities" lines={2} />
      ) : c.error && !c.data ? (
        <ErrorBox error={c.error} title="Sandbox capabilities unavailable" onRetry={() => void c.refetch()} />
      ) : c.data ? (
        <div className="space-y-2 text-sm">
          <p className="text-muted">{c.data.statement}</p>
          <ul className="flex flex-wrap gap-2">
            {c.data.backends.map((b) => (
              <li key={b.name}><Badge tone={b.availability === "available" ? "ok" : "warm"} title={b.detail}>{b.name}: {b.availability}</Badge></li>
            ))}
          </ul>
        </div>
      ) : null}
    </Card>
  );
}

function RunForm({ idea, onRan }: { idea: IdeaOut; onRan: (run: SandboxRunOut, idea: IdeaOut) => void }) {
  const { toast } = useToast();
  const arts = usePolling((s) => innovationApi.artifacts(idea.id, s), { deps: ["run-artifacts", idea.id, idea.artifact_count] });
  const code = arts.data?.filter((a) => a.kind === "code") ?? [];
  const tests = arts.data?.filter((a) => a.kind === "tests") ?? [];
  const [codeId, setCodeId] = useState("");
  const [testsId, setTestsId] = useState("");
  const [isolation, setIsolation] = useState<"best_effort" | "strict">("best_effort");
  const [approval, setApproval] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = codeId || code[0]?.id || "";

  async function run(): Promise<void> {
    if (!chosen) return;
    setBusy(true);
    setError(null);
    try {
      const r = await innovationApi.prototypeRun(idea.id, {
        code_artifact_id: chosen,
        tests_artifact_id: testsId || null,
        isolation,
        approval_id: approval.trim() || null,
      });
      toast(`Run ${RUN_STATUS[r.status].label.toLowerCase()}`, r.status === "succeeded" ? "ok" : "info");
      onRan(r, await innovationApi.idea(idea.id));
    } catch (e) {
      const info = toErrorInfo(e);
      setError(
        info.status === 409 || info.code === "approval_required"
          ? `An approval bound to this exact run is required (${info.message}). Request it in Security, then paste its id here.`
          : `${info.message}${info.requestId ? ` (request id ${info.requestId})` : ""}`,
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title="Run prototype" description="Runs only inside the sandbox module." />
      {arts.loading && !arts.data ? (
        <LoadingState label="Loading artifacts" lines={2} />
      ) : code.length === 0 ? (
        <p className="text-sm text-muted">Add an artifact of kind code first (Artifacts tab).</p>
      ) : (
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void run(); }}>
          <Field label="Code artifact">
            {(p) => (
              <select value={chosen} onChange={(e) => setCodeId(e.target.value)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm" {...p}>
                {code.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            )}
          </Field>
          <Field label="Tests artifact (optional)">
            {(p) => (
              <select value={testsId} onChange={(e) => setTestsId(e.target.value)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm" {...p}>
                <option value="">No tests</option>
                {tests.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select>
            )}
          </Field>
          <Field label="Isolation" hint="Strict is refused when the backend cannot guarantee network and filesystem isolation.">
            {(p) => (
              <select value={isolation} onChange={(e) => setIsolation(e.target.value as "best_effort" | "strict")} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm" {...p}>
                <option value="best_effort">Best effort</option>
                <option value="strict">Strict</option>
              </select>
            )}
          </Field>
          <Field label="Approval id (if policy requires one)">{(p) => <Input value={approval} onChange={(e) => setApproval(e.target.value)} className="font-mono text-xs" {...p} />}</Field>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <Button type="submit" variant="primary" loading={busy}>Run in sandbox</Button>
        </form>
      )}
    </Card>
  );
}

function RunCard({ id, defaultOpen }: { id: string; defaultOpen: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const r = usePolling((s) => innovationApi.run(id, s), {
    deps: ["run", id],
    enabled: open,
    intervalMs: 2000,
    stopWhen: (d) => d.status !== "queued" && d.status !== "running",
  });
  const run = r.data;
  const st = run ? RUN_STATUS[run.status] : null;
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">
          Run <span className="font-mono">{shortId(id)}</span>
          {st && <Badge tone={st.tone} className="ml-2">{st.label}</Badge>}
        </h3>
        <Button size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"}</Button>
      </div>
      {open && (r.loading && !run ? <LoadingState label="Loading run" className="mt-3" /> : r.error && !run ? <div className="mt-3"><ErrorBox error={r.error} title="Could not load run" onRetry={() => void r.refetch()} /></div> : run && <RunBody run={run} />)}
    </Card>
  );
}

function RunBody({ run }: { run: SandboxRunOut }) {
  const sa = run.static_analysis;
  return (
    <div className="mt-3 space-y-4 text-sm">
      <p className="text-xs text-muted">
        {run.backend} backend · isolation requested: {run.isolation_requested} · purpose {run.purpose} · {formatDuration(run.duration_ms)} · {formatDateTime(run.created_at)} · exit {run.exit_code ?? "none"}
        {run.timed_out && " · timed out"}
      </p>
      {run.refused_reason && <p role="status" className="rounded-lg border border-warm/40 bg-warm/10 p-3 text-warm">Refused: {run.refused_reason}</p>}

      <section aria-label="Isolation guarantees">
        <h4 className="mb-1 text-xs font-semibold text-muted">Isolation actually achieved</h4>
        <ul className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
          {GUARANTEE_LABELS.map(([k, label]) => (
            <li key={k} className="flex justify-between gap-2"><span className="text-muted">{label}</span><Yes value={run.guarantees[k] as boolean} yes="Guaranteed" no="Not guaranteed" /></li>
          ))}
        </ul>
        {run.guarantees.notes.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs text-muted">{run.guarantees.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
      </section>

      {run.tests ? (
        <section aria-label="Test results">
          <h4 className="mb-1 text-xs font-semibold text-muted">Tests</h4>
          <p className="tabular-nums">{run.tests.passed} passed, {run.tests.failed} failed, {run.tests.errors} errors of {run.tests.total}</p>
          {run.tests.details.length > 0 && <pre tabIndex={0} aria-label="Test details" className="mt-2 max-h-48 overflow-auto rounded-lg bg-bg p-3 font-mono text-xs">{JSON.stringify(run.tests.details, null, 2)}</pre>}
        </section>
      ) : (
        <p className="text-xs text-muted">No tests were run.</p>
      )}

      <section aria-label="Static analysis">
        <h4 className="mb-1 text-xs font-semibold text-muted">Static analysis</h4>
        {!sa ? (
          <p className="text-xs text-muted">Not run.</p>
        ) : (
          <div className="space-y-1 text-xs">
            <p className="text-muted">Tools run: {sa.tools_run.join(", ") || "none"}{sa.tools_unavailable.length > 0 && `; unavailable: ${sa.tools_unavailable.join(", ")}`}</p>
            {sa.blocked && <p className="text-warm">A high-severity finding blocked execution.</p>}
            {sa.findings.length === 0 ? <p className="text-muted">No findings.</p> : (
              <ul className="space-y-1">
                {sa.findings.map((f, i) => <li key={i}><Badge tone={f.severity === "high" ? "danger" : f.severity === "medium" ? "warm" : "neutral"}>{f.severity}</Badge> <span className="font-mono">{f.tool}:{f.rule}</span>{f.line != null && ` line ${f.line}`}: {f.message}</li>)}
              </ul>
            )}
          </div>
        )}
      </section>

      <Log label="stdout" text={run.stdout} />
      <Log label="stderr" text={run.stderr} />
      <RunArtifacts run={run} />
    </div>
  );
}

function Log({ label, text }: { label: string; text: string }) {
  return (
    <section aria-label={label}>
      <h4 className="mb-1 text-xs font-semibold text-muted">{label}</h4>
      {text ? <pre tabIndex={0} className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-bg p-3 font-mono text-xs">{text}</pre> : <p className="text-xs text-muted">Empty.</p>}
    </section>
  );
}

function RunArtifacts({ run }: { run: SandboxRunOut }) {
  const a = usePolling((s) => innovationApi.runArtifacts(run.id, s), { deps: ["run-art", run.id], enabled: run.artifacts.length > 0 });
  const [err, setErr] = useState<unknown>(null);
  async function download(name: string): Promise<void> {
    setErr(null);
    try {
      const blob = await innovationApi.runArtifactBlob(run.id, name);
      const url = URL.createObjectURL(blob);
      const el = document.createElement("a");
      el.href = url;
      el.download = name;
      el.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setErr(e);
    }
  }
  return (
    <section aria-label="Run artifacts">
      <h4 className="mb-1 text-xs font-semibold text-muted">Artifacts</h4>
      {run.artifacts.length === 0 ? <p className="text-xs text-muted">None produced.</p> : a.error && !a.data ? <ErrorBox error={a.error} title="Could not list artifacts" onRetry={() => void a.refetch()} /> : (
        <ul className="space-y-1">
          {(a.data ?? run.artifacts.map((n) => ({ name: n, size: 0, sha256: "", content_type: "" }))).map((x) => (
            <li key={x.name} className="flex items-center justify-between gap-2 text-xs">
              <span className="min-w-0 break-all font-mono">{x.name}{x.size > 0 && <span className="text-muted"> · {formatBytes(x.size)}</span>}</span>
              <Button size="sm" onClick={() => void download(x.name)}>Download</Button>
            </li>
          ))}
        </ul>
      )}
      {err != null && <div className="mt-2"><ErrorBox error={err} title="Download failed" /></div>}
    </section>
  );
}
