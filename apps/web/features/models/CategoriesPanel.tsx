"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { Field, Input, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import type { ModelOut } from "@/lib/api/types";
import { errInfo, useResource, type ErrInfo, type Resource } from "./api";
import { availTone, extApi, type RerankOut } from "./ext-api";
import { ErrBox } from "./shared";

const CATS: { id: string; label: string; match: RegExp; note: string }[] = [
  { id: "embedding", label: "Embedding", match: /embed/i, note: "Models that turn text into vectors." },
  { id: "rerank", label: "Rerank", match: /rerank/i, note: "Models that reorder retrieved candidates." },
  { id: "vision", label: "Vision", match: /vision|image/i, note: "Models that accept images." },
  { id: "speech", label: "Speech", match: /speech|audio|asr|tts|whisper/i, note: "Speech-to-text or text-to-speech models." },
];

function RerankTry() {
  const [query, setQuery] = useState("");
  const [cands, setCands] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ErrInfo | null>(null);
  const [out, setOut] = useState<RerankOut | null>(null);
  const list = cands.split("\n").map((s) => s.trim()).filter(Boolean);
  async function run(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { setOut(await extApi.rerank({ query: query.trim(), candidates: list })); } catch (x) { setErr(errInfo(x)); setOut(null); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Try reranking" description="Runs your candidates through the configured reranker. The result states whether it is neural." />
      <form onSubmit={run} className="space-y-3">
        <Field label="Query">{(p) => <Input {...p} value={query} onChange={(e) => setQuery(e.target.value)} maxLength={2000} />}</Field>
        <Field label="Candidates" hint="One per line.">{(p) => <Textarea {...p} rows={4} value={cands} onChange={(e) => setCands(e.target.value)} />}</Field>
        <Button type="submit" loading={busy} disabled={!query.trim() || list.length === 0}>Rerank</Button>
      </form>
      <div aria-live="polite" className="mt-3">
        {err && <ErrBox error={err} title="Rerank failed" />}
        {out && (
          <div className="text-sm">
            <p className="mb-2 flex items-center gap-2"><span className="font-medium">{out.reranker}</span><Badge tone={out.neural ? "ok" : "warm"}>{out.neural ? "neural" : "not neural (lexical fallback)"}</Badge></p>
            <ol className="space-y-1">{out.items.map((i) => <li key={i.index} className="flex justify-between gap-3 border-b border-line py-1"><span className="break-words">{i.text}</span><span className="tabular-nums text-muted">{i.score.toFixed(3)}</span></li>)}</ol>
          </div>
        )}
      </div>
    </Card>
  );
}

export function CategoriesPanel({ models }: { models: Resource<ModelOut[]> }) {
  const providers = useResource((s) => extApi.embProviders(s));
  const stats = useResource((s) => extApi.embStats(s));
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Embedding providers" description="Availability is reported by the backend. The local hash embedder is deterministic and not neural." actions={<Button size="sm" variant="ghost" onClick={providers.reload}>Refresh</Button>} />
        {providers.loading && !providers.data ? <LoadingState label="Loading providers" lines={2} /> : providers.error ? <ErrBox error={providers.error} onRetry={providers.reload} /> :
          (providers.data ?? []).length === 0 ? <p className="text-sm text-muted">No embedding providers are registered.</p> : (
            <ul className="divide-y divide-line text-sm">
              {providers.data!.map((p) => (
                <li key={p.name} className="py-2">
                  <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{p.name}</span><span className="text-muted">{p.model} · v{p.version} · {p.dim ?? "unknown"} dims</span>
                    <Badge tone={availTone(p.availability)}>{p.availability.replace("_", " ")}</Badge><Badge tone={p.neural ? "ok" : "warm"}>{p.neural ? "neural" : "not neural"}</Badge></div>
                  {p.detail && <p className="mt-0.5 text-xs text-muted">{p.detail}</p>}
                </li>
              ))}
            </ul>
          )}
        {stats.data && <p className="mt-3 text-xs text-muted">Stored vectors: {stats.data.total}; stale (different model or version than the default): {stats.data.stale}.</p>}
      </Card>

      {models.loading && !models.data ? <LoadingState label="Loading registry" lines={3} /> : models.error ? <ErrBox error={models.error} onRetry={models.reload} /> : (
        <div className="grid gap-4 md:grid-cols-2">
          {CATS.map((c) => {
            const hits = (models.data ?? []).filter((m) => m.capabilities.some((x) => c.match.test(x)) || c.match.test(m.name));
            return (
              <Card key={c.id}>
                <CardHeader title={`${c.label} models`} description={c.note} />
                {hits.length === 0 ? <p className="text-sm text-muted">None in the registry. Discover or register one in the Registry tab; none is assumed.</p> : (
                  <ul className="space-y-1.5 text-sm">
                    {hits.map((m) => <li key={m.id} className="flex flex-wrap items-center gap-2"><span className="break-all font-medium">{m.display_name || m.name}</span><span className="text-xs text-muted">{m.provider_name}</span>{m.simulated && <Badge tone="warm">simulated</Badge>}{!m.enabled && <Badge>disabled</Badge>}</li>)}
                  </ul>
                )}
              </Card>
            );
          })}
        </div>
      )}
      <RerankTry />
    </div>
  );
}
