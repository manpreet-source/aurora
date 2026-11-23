"use client";

import { useEffect, useState } from "react";
import { Badge, Button } from "@/components/ui";
import type { ApprovalOut } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { asCitations, asStrings, safeUrl, type AgentTurn, type Citation } from "./agent-types";
import { ApprovalCard } from "./ApprovalCard";
import { chatApi, errorInfo } from "./api";

const tone = (s: string) => (s === "succeeded" ? "ok" : s === "failed" || s === "denied" || s === "error" ? "danger" : "warm");

function Timeline({ t }: { t: AgentTurn }) {
  const ex = t.executions ?? [];
  return (
    <details className="rounded-lg border border-line bg-bg/40 p-2 text-xs" open>
      <summary className="cursor-pointer font-medium">Execution timeline</summary>
      {t.timelineError && <p className="mt-1 text-muted">Some records could not be read: {t.timelineError}</p>}
      <ol className="mt-2 space-y-1.5 border-l border-line pl-3" aria-label="Agent and tool execution timeline">
        <li>
          <span className="font-medium">{t.agentName}</span> started
          <time className="ml-1 text-muted" dateTime={t.run?.created_at ?? t.createdAt}>{formatDateTime(t.run?.created_at ?? t.createdAt)}</time>
        </li>
        {ex.map((e) => (
          <li key={e.id}>
            <span className="font-mono">{e.tool}</span> <Badge tone={tone(e.status)}>{e.status}</Badge>{" "}
            <span className="text-muted">{e.risk_level} risk, {Math.round(e.duration_ms)} ms</span>
            {e.error && <p className="text-danger">{e.error}</p>}
            {e.output_preview && <p className="line-clamp-2 break-words text-muted">Output (untrusted data): {e.output_preview}</p>}
          </li>
        ))}
        {t.executions !== null && ex.length === 0 && <li className="text-muted">No tool calls were recorded for this run.</li>}
        {t.run && (
          <li>
            Run <Badge tone={tone(t.run.status)}>{t.run.status}</Badge>
            {t.run.finished_at && <time className="ml-1 text-muted" dateTime={t.run.finished_at}>{formatDateTime(t.run.finished_at)}</time>}
            {t.run.error && <p className="text-danger">{t.run.error}</p>}
          </li>
        )}
      </ol>
    </details>
  );
}

function Reasoning({ out }: { out: Record<string, unknown> }) {
  const steps = asStrings(out["trace_summary"]);
  if (steps.length === 0 && !out["trace_note"]) return null;
  const checks = Array.isArray(out["tool_checks"]) ? (out["tool_checks"] as { expression: string; status: string; result?: unknown }[]) : [];
  return (
    <details className="rounded-lg border border-line bg-bg/40 p-2 text-xs">
      <summary className="cursor-pointer font-medium">Reasoning summary</summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        {steps.map((s, i) => (
          <li key={i} className="break-words">{s}</li>
        ))}
      </ol>
      {steps.length === 0 && <p className="mt-1 text-muted">The agent produced no step summary.</p>}
      {checks.length > 0 && (
        <ul className="mt-2 space-y-0.5">
          {checks.map((c, i) => (
            <li key={i} className="font-mono">
              {c.expression} {"->"} {c.status === "succeeded" ? String(c.result) : <span className="text-danger">{c.status}</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-muted">{typeof out["trace_note"] === "string" ? out["trace_note"] : "Summary of key steps only; raw reasoning is not shown."}</p>
    </details>
  );
}

function CitationItem({ c }: { c: Citation }) {
  const href = safeUrl(c.url) ?? (c.doi ? safeUrl(`https://doi.org/${c.doi}`) : null);
  return (
    <li id={`cite-${c.id}`} className="rounded-lg border border-line bg-bg/40 p-2 text-xs">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="accent">{c.id}</Badge>
        {c.source && <Badge>{c.source}</Badge>}
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium text-accent underline-offset-2 hover:underline">
            {c.title}
          </a>
        ) : (
          <span className="font-medium">{c.title}</span>
        )}
      </div>
      {c.authors && c.authors.length > 0 && <p className="mt-0.5 text-muted">{c.authors.join(", ")}</p>}
      <p className="mt-0.5 break-all text-muted">
        {c.ref ?? "no reference"}
        {c.license ? ` - license: ${c.license}` : " - license unknown"}
      </p>
      {c.attribution && <p className="text-muted">{c.attribution}</p>}
    </li>
  );
}

function Citations({ out }: { out: Record<string, unknown> }) {
  const cites = asCitations(out["citations"]);
  const evidence = asCitations(out["evidence"]);
  const invalid = asStrings(out["invalid_citations"]);
  const status = Array.isArray(out["source_status"]) ? (out["source_status"] as { source: string; status: string; detail: string }[]) : [];
  const failing = status.filter((s) => s.status !== "ok" && s.status !== "cached");
  if (cites.length === 0 && evidence.length === 0 && failing.length === 0 && invalid.length === 0) return null;
  return (
    <section aria-label="Research sources" className="space-y-1.5">
      <h4 className="text-xs font-semibold">Sources cited ({cites.length}) <span className="font-normal text-muted">of {evidence.length} retrieved; external content is untrusted data</span></h4>
      {cites.length > 0 ? (
        <ul className="space-y-1.5">{cites.map((c) => <CitationItem key={c.id} c={c} />)}</ul>
      ) : (
        <p className="text-xs text-muted">The answer cites no retrieved source. Treat it as uncited.</p>
      )}
      {invalid.length > 0 && <p role="alert" className="text-xs text-danger">Invalid citation ids ignored (not retrieved): {invalid.join(", ")}</p>}
      {typeof out["warning"] === "string" && <p className="text-xs text-warm">{out["warning"]}</p>}
      {failing.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Source problems">
          {failing.map((s) => (
            <li key={s.source}><Badge tone="warm" title={s.detail}>{s.source}: {s.status}</Badge></li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function AgentTurnView({ t, onRetry, onApprovalChange }: { t: AgentTurn; onRetry: () => void; onApprovalChange: () => void }) {
  const [approval, setApproval] = useState<ApprovalOut | null>(null);
  const [aerr, setAerr] = useState<string | null>(null);
  useEffect(() => {
    if (t.state !== "approval_required" || !t.approvalId) return;
    let cancelled = false;
    chatApi
      .getApproval(t.approvalId)
      .then((a) => !cancelled && setApproval(a))
      .catch((e) => !cancelled && setAerr(errorInfo(e).message));
    return () => {
      cancelled = true;
    };
  }, [t.state, t.approvalId]);

  const out = t.out?.output ?? {};
  const summary = typeof out["summary"] === "string" ? (out["summary"] as string) : "";
  return (
    <article className="flex justify-start" aria-label={`${t.agentName} agent reply`}>
      <div className="w-full max-w-[min(48rem,100%)] space-y-2.5 rounded-2xl border border-accent/25 bg-white/3 px-4 py-3">
        <header className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
          <span className="font-medium text-text">{t.agentName}</span>
          <Badge tone="accent">{t.research ? "research mode" : "agent"}</Badge>
          {t.out?.simulated && <Badge tone="warm" title="The model provider was the deterministic local fallback or a test stub">simulated</Badge>}
          {t.out && <Badge tone={tone(t.out.status)}>{t.out.status}</Badge>}
          {t.out?.provider_label && <span>{t.out.provider_label}</span>}
          <time dateTime={t.createdAt}>{formatDateTime(t.createdAt)}</time>
        </header>
        <p className="text-xs text-muted">Request: {t.input}</p>
        {t.state === "running" && <p role="status" className="text-sm text-muted animate-aurora-pulse">{t.agentName} is working. The run is bounded by server-side limits.</p>}
        {t.state === "error" && (
          <p role="alert" className="text-sm text-danger">
            Agent run failed: {t.error}
            {t.requestId ? ` (request ${t.requestId})` : ""}
          </p>
        )}
        {t.state === "approval_required" && (
          <div className="space-y-2">
            <p role="status" className="text-sm text-warm">This action needs human approval before it can run.</p>
            {approval ? (
              <ul>
                <ApprovalCard
                  approval={approval}
                  onDecided={(a) => {
                    setApproval(a);
                    onApprovalChange();
                  }}
                />
              </ul>
            ) : (
              <p className="text-xs text-muted">{aerr ? `Approval details unavailable: ${aerr}` : t.approvalId ? "Loading approval…" : "No approval id was returned."}</p>
            )}
            {approval?.status === "approved" && <Button size="sm" variant="primary" onClick={onRetry}>Run again with approval</Button>}
          </div>
        )}
        {t.out && (
          <>
            {summary ? <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{summary}</p> : <p className="text-sm text-muted">The agent returned no summary.</p>}
            {t.out.error && <p className="text-xs text-danger">{t.out.error}</p>}
            {typeof out["confidence"] === "number" ? <p className="text-xs text-muted">Self-reported confidence: {out["confidence"]}</p> : <p className="text-xs text-muted">No confidence value is derivable for this result.</p>}
            <Reasoning out={out} />
            <Citations out={out} />
            <Timeline t={t} />
            <p className="text-[11px] text-muted">Run {t.out.run_id} - {t.out.tool_calls} tool call(s). Agent turns are stored as agent runs, not as conversation messages.</p>
          </>
        )}
      </div>
    </article>
  );
}
