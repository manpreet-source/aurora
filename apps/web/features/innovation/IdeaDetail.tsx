"use client";

import { useState } from "react";
import { Badge, Button, Card, CardHeader, Field, Tabs, Textarea, useToast } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { innovationApi, toErrorInfo, type IdeaOut, type IdeaStage } from "./api";
import { ArtifactsPanel } from "./ArtifactsPanel";
import { StageBadge } from "./parts";
import { ReviewPanel } from "./ReviewPanel";
import { RunsPanel } from "./RunsPanel";
import { BOARD_STAGES, STAGE, advanceBody, advanceTargets, has, shortId } from "./util";

export interface Me { id: string; perms: string[] }

export function IdeaDetail({ idea, me, onUpdated, onBack }: { idea: IdeaOut; me: Me; onUpdated: (i: IdeaOut) => void; onBack: () => void }) {
  const [tab, setTab] = useState("overview");
  return (
    <div className="space-y-4">
      <Button variant="ghost" size="sm" onClick={onBack}>Back to board</Button>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold tracking-tight">{idea.title}</h2>
            <p className="mt-1 text-xs text-muted">
              {idea.domain ? `${idea.domain} · ` : ""}created {formatDateTime(idea.created_at)} · id <span className="font-mono">{shortId(idea.id)}</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StageBadge stage={idea.stage} />
            {idea.generated_by_agent && <Badge tone="warm" title="Proposed by an agent; not verified">Machine-proposed by {idea.generated_by_agent}</Badge>}
          </div>
        </div>
        <Track stage={idea.stage} />
      </Card>
      <Tabs
        label="Idea sections"
        value={tab}
        onChange={setTab}
        items={[
          { id: "overview", label: "Overview", content: <Overview idea={idea} me={me} onUpdated={onUpdated} /> },
          { id: "artifacts", label: `Artifacts (${idea.artifact_count})`, content: <ArtifactsPanel idea={idea} me={me} onUpdated={onUpdated} /> },
          { id: "runs", label: `Sandbox runs (${idea.sandbox_run_ids.length})`, content: <RunsPanel idea={idea} me={me} onUpdated={onUpdated} /> },
          { id: "review", label: "Human review", content: <ReviewPanel idea={idea} me={me} onUpdated={onUpdated} /> },
        ]}
      />
    </div>
  );
}

function Track({ stage }: { stage: IdeaStage }) {
  const idx = BOARD_STAGES.indexOf(stage);
  return (
    <ol aria-label="Lifecycle progress" className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs">
      {BOARD_STAGES.map((s, i) => {
        const current = s === stage;
        const done = idx >= 0 && i < idx;
        return (
          <li key={s} aria-current={current ? "step" : undefined} className={current ? "font-semibold text-accent" : done ? "text-text" : "text-muted"}>
            {done ? "Done: " : ""}{STAGE[s].label}
          </li>
        );
      })}
      {idx < 0 && <li className="font-semibold text-warm">Closed: {STAGE[stage].label}</li>}
    </ol>
  );
}

function Overview({ idea, me, onUpdated }: { idea: IdeaOut; me: Me; onUpdated: (i: IdeaOut) => void }) {
  const { toast } = useToast();
  const targets = advanceTargets(idea.stage);
  const [to, setTo] = useState<IdeaStage>(targets[0] ?? idea.stage);
  const [notes, setNotes] = useState("");
  const [evalText, setEvalText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canWrite = has(me.perms, "innovation:write");

  async function advance(): Promise<void> {
    const { body, error: bad } = advanceBody(to, notes, evalText);
    if (!body) {
      setError(bad);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const i = await innovationApi.advance(idea.id, body);
      toast(`Moved to ${STAGE[i.stage].label}`, "ok");
      onUpdated(i);
    } catch (e) {
      const info = toErrorInfo(e);
      setError(`${info.message}${info.requestId ? ` (request id ${info.requestId})` : ""}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Description" />
        <p className="whitespace-pre-wrap text-sm text-text">{idea.description}</p>
        <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">
          <div><dt className="text-muted">Artifacts</dt><dd className="tabular-nums">{idea.artifact_count}</dd></div>
          <div><dt className="text-muted">Sandbox runs</dt><dd className="tabular-nums">{idea.sandbox_run_ids.length}</dd></div>
          <div><dt className="text-muted">Last test</dt><dd>{idea.last_test_passed === null ? "No test result recorded" : idea.last_test_passed ? "Passed" : "Failed"}</dd></div>
          <div><dt className="text-muted">Updated</dt><dd>{formatDateTime(idea.updated_at)}</dd></div>
        </dl>
        <h3 className="mt-5 text-xs font-semibold text-muted">Recorded evaluation</h3>
        {idea.evaluation ? (
          <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-bg-2 p-3 font-mono text-xs">{JSON.stringify(idea.evaluation, null, 2)}</pre>
        ) : (
          <p className="mt-1 text-sm text-muted">None recorded. Evaluation is whatever was supplied when advancing to Evaluation; it is stored verbatim, not computed.</p>
        )}
      </Card>
      <Card>
        <CardHeader title="Advance stage" description="Gates are enforced by the server; a refusal is shown as is. The release approval is only reachable through human review." />
        {!canWrite ? (
          <p className="text-sm text-muted">Your role does not include innovation:write.</p>
        ) : targets.length === 0 ? (
          <p className="text-sm text-muted">This idea is in a terminal stage ({STAGE[idea.stage].label}); it cannot advance.</p>
        ) : (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); void advance(); }}>
            <Field label="Move to">
              {(p) => (
                <select value={to} onChange={(e) => setTo(e.target.value as IdeaStage)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm" {...p}>
                  {targets.map((t) => <option key={t} value={t}>{STAGE[t].label}</option>)}
                </select>
              )}
            </Field>
            <Field label="Notes (optional)">{(p) => <Textarea value={notes} maxLength={4000} onChange={(e) => setNotes(e.target.value)} {...p} />}</Field>
            {to === "evaluation" && (
              <Field label="Evaluation (JSON object, optional)" hint='Structured criteria and scores you supply, for example {"criteria": {"clarity": 4}}. Recorded verbatim.'>
                {(p) => <Textarea value={evalText} onChange={(e) => setEvalText(e.target.value)} className="font-mono text-xs" spellCheck={false} {...p} />}
              </Field>
            )}
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <Button type="submit" variant="primary" loading={busy}>Advance</Button>
          </form>
        )}
      </Card>
    </div>
  );
}
