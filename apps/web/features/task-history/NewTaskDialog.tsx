"use client";
import { useEffect, useState } from "react";
import { Button, Dialog, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api/endpoints";
import type { JsonObject, TaskKindOut, TaskOut } from "@/lib/api/types";
import { errMessage } from "./shared";

export function NewTaskDialog({ open, kinds, onClose, onCreated }: { open: boolean; kinds: TaskKindOut[]; onClose: () => void; onCreated: (t: TaskOut) => void }) {
  const [kind, setKind] = useState("");
  const [title, setTitle] = useState("");
  const [input, setInput] = useState("{}");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) { setErr(null); setKind((k) => k || kinds[0]?.kind || ""); }
  }, [open, kinds]);

  const selected = kinds.find((k) => k.kind === kind);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr(null);
    let parsed: JsonObject;
    try {
      const v: unknown = JSON.parse(input || "{}");
      if (typeof v !== "object" || v === null || Array.isArray(v)) throw new Error("Input must be a JSON object.");
      parsed = v as JsonObject;
    } catch (ex) {
      setErr(ex instanceof SyntaxError ? "Input is not valid JSON." : errMessage(ex));
      return;
    }
    setBusy(true);
    try {
      onCreated(await api.tasks.create({ kind, title: title.trim(), input: parsed }));
      setTitle(""); setInput("{}");
      onClose();
    } catch (ex) {
      setErr(errMessage(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} title="Submit a task" description="Tasks run through the database-backed workflow engine. Policy, budget and STOP checks still apply."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="new-task-form" loading={busy} disabled={!kind || !title.trim()}>Submit</Button></>}>
      <form id="new-task-form" onSubmit={submit} className="space-y-4">
        <Field label="Kind" hint={selected ? `${selected.description} (risk: ${selected.risk_level}, maturity: ${selected.maturity})` : undefined}>
          {(p) => (
            <select {...p} value={kind} onChange={(e) => setKind(e.target.value)} className="h-10 w-full rounded-lg border border-line-strong bg-bg-2 px-3 text-sm text-text">
              {kinds.map((k) => <option key={k.kind} value={k.kind}>{k.kind}</option>)}
            </select>
          )}
        </Field>
        <Field label="Title">{(p) => <Input {...p} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required />}</Field>
        <Field label="Input (JSON object)" error={err}>{(p) => <Textarea {...p} value={input} onChange={(e) => setInput(e.target.value)} className="font-mono text-xs" spellCheck={false} />}</Field>
      </form>
    </Dialog>
  );
}
