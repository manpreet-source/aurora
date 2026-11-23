"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Input } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { errInfo, useResource, type ErrInfo } from "./api";
import { availTone, extApi, fmtBytes, type DownloadPlan, type HFModel } from "./ext-api";
import { ErrBox, SelectField } from "./shared";

const TAGS = ["", "text-generation", "feature-extraction", "sentence-similarity", "text-ranking", "image-text-to-text", "image-classification", "automatic-speech-recognition", "text-to-speech"];

export function HubPanel({ canPlan }: { canPlan: boolean }) {
  const { toast } = useToast();
  const status = useResource((s) => extApi.hfStatus(s));
  const plans = useResource((s) => extApi.hfPlans(s));
  const [q, setQ] = useState("");
  const [tag, setTag] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [results, setResults] = useState<HFModel[] | null>(null);
  const [planning, setPlanning] = useState<string | null>(null);

  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true); setErr(null);
    try { setResults(await extApi.hfSearch({ q: q.trim(), ...(tag ? { pipeline_tag: tag } : {}), limit: 20 })); }
    catch (x) { setErr(errInfo(x)); setResults(null); }
    finally { setBusy(false); }
  }

  async function plan(m: HFModel) {
    setPlanning(m.repo_id);
    try {
      await extApi.hfCreatePlan({ repo_id: m.repo_id, revision: "main", purpose: "Planned from the Model Centre" });
      toast(`Download plan created for ${m.repo_id}. Nothing was downloaded; it needs approval first.`, "ok");
      plans.reload();
    } catch (x) { const i = errInfo(x); toast(`Could not create plan: ${i.message}${i.requestId ? ` (request id ${i.requestId})` : ""}`, "error"); }
    finally { setPlanning(null); }
  }

  const st = status.data;
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Hugging Face Hub" description="Repository metadata only. Aurora never downloads weights from this page." />
        {status.loading && !st ? <LoadingState label="Checking Hub status" lines={1} /> : status.error ? <ErrBox error={status.error} onRetry={status.reload} /> : st && (
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={availTone(st.availability)}>{st.availability.replace("_", " ")}</Badge>
            <Badge tone={st.live_verified ? "ok" : "warm"}>{st.live_verified ? "live call verified" : "live access not verified"}</Badge>
            <Badge>{st.token_configured ? "token configured" : "no token (optional)"}</Badge>
            <span className="text-muted">{st.detail}</span>
          </p>
        )}
      </Card>

      <form onSubmit={search} role="search" aria-label="Search Hugging Face repositories" className="grid gap-3 sm:grid-cols-[1fr_14rem_auto] sm:items-end">
        <Field label="Search repositories">{(p) => <Input {...p} value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. bge-small, whisper" />}</Field>
        <Field label="Pipeline">{(p) => <SelectField {...p} value={tag} onChange={(e) => setTag(e.target.value)}>{TAGS.map((t) => <option key={t} value={t}>{t || "any"}</option>)}</SelectField>}</Field>
        <Button type="submit" variant="primary" loading={busy} disabled={!q.trim()}>Search</Button>
      </form>

      <div aria-live="polite">
        {err && <ErrBox error={err} title="Search failed" onRetry={() => void search(new Event("submit") as unknown as React.FormEvent)} />}
        {results && results.length === 0 && <EmptyState title="No repositories found" description="The Hub returned no results for this query. If the Hub is unreachable, the status above says so." />}
        {results && results.length > 0 && (
          <ul className="grid gap-3 md:grid-cols-2">
            {results.map((m) => (
              <li key={m.repo_id} className="rounded-(--radius-card) border border-line bg-surface/60 p-4">
                <div className="flex items-start justify-between gap-2">
                  <a href={m.source_url} target="_blank" rel="noopener noreferrer" className="break-all text-sm font-semibold text-accent hover:underline">{m.repo_id}<span className="sr-only"> (opens Hugging Face)</span></a>
                  {m.gated && <Badge tone="warm">gated</Badge>}
                </div>
                <p className="mt-1 flex flex-wrap gap-1.5 text-xs text-muted">
                  {m.pipeline_tag && <Badge>{m.pipeline_tag}</Badge>}
                  <span>licence: {m.license ?? "not stated"}</span>
                  <span>size: {fmtBytes(m.size_bytes)}</span>
                  <span>{m.downloads ?? "?"} downloads</span>
                </p>
                {m.licence_warnings.length > 0 && (
                  <ul className="mt-2 space-y-0.5 text-xs text-warm">{m.licence_warnings.map((w, i) => <li key={i}>Warning: {w}</li>)}</ul>
                )}
                {canPlan
                  ? <Button className="mt-3" size="sm" loading={planning === m.repo_id} onClick={() => void plan(m)}>Create download plan</Button>
                  : <p className="mt-3 text-xs text-muted">Creating a plan needs the hf:manage permission.</p>}
              </li>
            ))}
          </ul>
        )}
      </div>

      <Card>
        <CardHeader title="Download plans" description="A plan records intent and licence warnings. Fetching weights needs a separate approval." actions={<Button size="sm" variant="ghost" onClick={plans.reload}>Refresh</Button>} />
        {plans.loading && !plans.data ? <LoadingState label="Loading plans" lines={2} /> : plans.error ? <ErrBox error={plans.error} onRetry={plans.reload} /> :
          (plans.data?.items.length ?? 0) === 0 ? <p className="text-sm text-muted">No download plans yet.</p> : (
            <ul className="divide-y divide-line text-sm">
              {plans.data!.items.map((p: DownloadPlan) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span className="break-all font-medium">{p.repo_id}<span className="text-muted"> @ {p.revision}</span></span>
                  <span className="flex items-center gap-2 text-xs text-muted"><span>{fmtBytes(p.estimated_size_bytes)}</span><Badge tone={p.status === "approved" ? "ok" : p.status === "rejected" ? "danger" : "warm"}>{p.status.replace("_", " ")}</Badge></span>
                </li>
              ))}
            </ul>
          )}
      </Card>
    </div>
  );
}
