"use client";
import { useState, type FormEvent } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, LoadingState, Textarea } from "@/components/ui";
import { cognitiveApi } from "./api";
import { LoadError } from "./Shared";
import { useAction, useLoad } from "./use-load";
import { fmtTime, splitLines } from "./util";
import type { ResearchArea } from "./types";

const AREAS: { id: ResearchArea; label: string }[] = [
  { id: "bci", label: "Brain-computer interface" }, { id: "neural_interface", label: "Neural interface" },
  { id: "cognitive_modelling", label: "Cognitive modelling" }, { id: "other", label: "Other" },
];

export function RegistryPanel({ canRun }: { canRun: boolean }) {
  const list = useLoad((s) => cognitiveApi.registry(s));
  const [title, setTitle] = useState("");
  const [area, setArea] = useState<ResearchArea>("bci");
  const [summary, setSummary] = useState("");
  const [refs, setRefs] = useState("");
  const add = useAction(cognitiveApi.addEntry);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const out = await add.run({ title, area, summary, references: splitLines(refs) });
    if (out) { setTitle(""); setSummary(""); setRefs(""); list.reload(); }
  };
  return (
    <div className="space-y-6">
      <Card className="border-warm/30">
        <p className="text-sm text-text"><Badge tone="warm">Experimental</Badge>{" "}
          This registry is a literature and ideas list. AURORA has no brain-computer-interface or neural hardware support; no entry implies a working device or integration.</p>
      </Card>
      <Card>
        <CardHeader title="Registry entries" actions={<Button size="sm" onClick={list.reload} loading={list.loading}>Refresh</Button>} />
        {list.loading && !list.data && <LoadingState label="Loading registry" />}
        {list.error && <LoadError error={list.error} onRetry={list.reload} what="research registry" />}
        {list.data && (list.data.length === 0 ? <EmptyState title="No entries yet" description="Add the first literature note below." /> : (
          <ul className="divide-y divide-line">
            {list.data.map((en) => (
              <li key={en.id} className="space-y-1 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-medium text-text">{en.title}</h3>
                  <Badge tone="accent">{AREAS.find((a) => a.id === en.area)?.label ?? en.area}</Badge>
                  <Badge tone="warm">{en.maturity}</Badge>
                  <Badge>{en.hardware_claims ? "hardware claims" : "no hardware support"}</Badge>
                </div>
                <p className="text-sm text-muted">{en.summary}</p>
                {en.references.length > 0 && <ul className="list-disc pl-4 text-xs text-muted">{en.references.map((r) => <li key={r} className="break-words">{r}</li>)}</ul>}
                <p className="text-[11px] text-muted">Added {fmtTime(en.created_at)}</p>
              </li>
            ))}
          </ul>
        ))}
      </Card>
      <Card>
        <CardHeader title="Add entry" description="References are plain text. Nothing is fetched or verified automatically." />
        <form onSubmit={submit} className="grid gap-4 lg:grid-cols-2">
          <Field label="Title">{(p) => <Input {...p} required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
          <Field label="Area">{(p) => (
            <select {...p} value={area} onChange={(e) => setArea(e.target.value as ResearchArea)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text">
              {AREAS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
            </select>
          )}</Field>
          <Field label="Summary">{(p) => <Textarea {...p} required maxLength={4000} value={summary} onChange={(e) => setSummary(e.target.value)} />}</Field>
          <Field label="References" hint="One per line, up to 30.">{(p) => <Textarea {...p} value={refs} onChange={(e) => setRefs(e.target.value)} />}</Field>
          <div className="lg:col-span-2">
            <Button type="submit" variant="primary" loading={add.pending} disabled={!canRun || !title.trim() || !summary.trim() || splitLines(refs).length > 30}>Add entry</Button>
            {!canRun && <p className="mt-2 text-xs text-warm">Requires the cognitive:run permission.</p>}
            {add.error && <div className="mt-3"><LoadError error={add.error} what="registry entry" perm="cognitive:run" /></div>}
          </div>
        </form>
      </Card>
    </div>
  );
}
