"use client";
import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Field, Textarea } from "@/components/ui/Input";
import { LoadingState } from "@/components/ui/Skeleton";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/lib/format";
import type { ScanOut } from "@/lib/api/types";
import { securityApi, toErr, usePaged } from "./api";
import { ErrBox, LoadMore, mono, RiskBadge, Select, VerdictBadge } from "./shared";

const VERDICTS = [["", "All"], ["suspicious", "Suspicious"], ["blocked", "Blocked"], ["clean", "Clean"]] as const;
const SOURCES = [["user_input", "User input"], ["upload", "Upload"], ["memory", "Memory"], ["tool_output", "Tool output"], ["model_output", "Model output"]] as const;

function Scanner({ onScanned }: { onScanned: () => void }) {
  const { toast } = useToast();
  const [text, setText] = useState("");
  const [source, setSource] = useState("user_input");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<ScanOut | null>(null);
  async function run() {
    setBusy(true);
    try { setRes(await securityApi.scan({ text, source })); onScanned(); }
    catch (e) { setRes(null); toast(toErr(e).message, "error"); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title="Injection scanner" description="Rule-based, no network. A clean verdict is not a guarantee of safety; the scanner only matches known patterns. Text is treated as data and never executed." />
      <div className="space-y-3">
        <Field label="Text to scan">{(p) => <Textarea {...p} maxLength={200000} value={text} onChange={(e) => setText(e.target.value)} />}</Field>
        <div className="flex flex-wrap items-end gap-3">
          <Select label="Source" value={source} onChange={setSource} options={SOURCES} />
          <Button variant="primary" onClick={run} loading={busy} disabled={!text.trim()}>Scan</Button>
        </div>
      </div>
      {res && (
        <div className="mt-4 space-y-2" aria-live="polite">
          <div className="flex items-center gap-2 text-sm"><VerdictBadge v={res.verdict} /><span className="text-xs text-muted">scanner {res.scanner_version}</span></div>
          {res.findings.length === 0 ? <p className="text-sm text-muted">No rules matched.</p> : (
            <ul className="space-y-2">
              {res.findings.map((f, i) => (
                <li key={i} className="rounded-lg border border-line p-3 text-sm">
                  <div className="flex items-center gap-2"><span className="font-mono text-xs">{f.rule}</span><RiskBadge level={f.severity} />{f.offset != null && <span className="text-xs text-muted">offset {f.offset}</span>}</div>
                  <pre className={`${mono} mt-1 whitespace-pre-wrap text-muted`}>{f.excerpt}</pre>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}

export function FindingsPanel() {
  const [verdict, setVerdict] = useState("");
  const p = usePaged((c, s) => securityApi.findings({ verdict, cursor: c }, s), `findings:${verdict}`);
  return (
    <div className="space-y-4">
      <Scanner onScanned={p.reload} />
      <Card>
        <CardHeader title="Recorded findings" description="Scan results recorded by uploads, chat, memory and manual scans. Original text is not stored here." actions={<Select label="Verdict" value={verdict} onChange={setVerdict} options={VERDICTS} />} />
        {p.loading && p.items.length === 0 ? <LoadingState label="Loading findings" /> : p.error && p.items.length === 0 ? <ErrBox error={p.error} onRetry={p.reload} /> :
          p.items.length === 0 ? <EmptyState title="No findings" description="Nothing has been recorded for this filter." /> : (
          <>
            <Table caption="Recorded scan findings">
              <THead><Tr><Th>When</Th><Th>Source</Th><Th>Verdict</Th><Th>Severity</Th><Th>Rules</Th><Th>Reference</Th></Tr></THead>
              <TBody>
                {p.items.map((f) => (
                  <Tr key={f.id}>
                    <Td className="whitespace-nowrap">{formatDateTime(f.created_at)}</Td>
                    <Td>{f.source}</Td>
                    <Td><VerdictBadge v={f.verdict} /></Td>
                    <Td><RiskBadge level={f.severity} /></Td>
                    <Td><div className="flex flex-wrap gap-1">{f.rules.map((r) => <Badge key={r}>{r}</Badge>)}</div></Td>
                    <Td className={mono}>{f.resource_ref ?? "-"}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
            <LoadMore p={p} />
          </>
        )}
      </Card>
    </div>
  );
}
