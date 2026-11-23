"use client";
import { Badge } from "@/components/ui/Badge";
import { Table, TBody, Td, Th, THead, Tr } from "@/components/ui/Table";
import { formatPercent } from "@/lib/format";
import type { SuiteScore } from "./api";
import { Json, Metrics, num, SimBadge } from "./shared";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const arr = (v: unknown): Obj[] => (Array.isArray(v) ? v.filter(isObj) : []);

function ScoreTable({ scores, caption }: { scores: SuiteScore[]; caption: string }) {
  return (
    <Table caption={caption}>
      <THead><Tr><Th>Suite</Th><Th>Score</Th><Th>Executed / total</Th></Tr></THead>
      <TBody>
        {scores.map((s) => (
          <Tr key={s.suite_key}>
            <Td className="font-mono text-xs">{s.suite_key}</Td>
            <Td className="tabular-nums">{s.score === null ? "not executed" : formatPercent(s.score, 1)}</Td>
            <Td className="tabular-nums">{s.executed} / {s.total}</Td>
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}

/** Renders one evidence record from the API. Known shapes get tables; anything else is shown verbatim, never reinterpreted. */
export function EvidenceBlock({ title, data, empty }: { title: string; data: Obj | null; empty: string }) {
  if (!data) return <section aria-label={title}><h4 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h4><p className="mt-1 text-sm text-muted">{empty}</p></section>;
  const scores = arr(data.scores) as unknown as SuiteScore[];
  const deltas = arr(data.deltas);
  const reasons = Array.isArray(data.reasons) ? (data.reasons as unknown[]).map(String) : [];
  const notes = Array.isArray(data.notes) ? (data.notes as unknown[]).map(String) : [];
  const verdict = typeof data.verdict === "string" ? data.verdict : null;
  const scalar: Obj = Object.fromEntries(Object.entries(data).filter(([, v]) => ["number", "string", "boolean"].includes(typeof v)));
  return (
    <section aria-label={title} className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h4>
        {data.simulated === true && <SimBadge />}
        {verdict && <Badge tone={verdict === "pass" ? "ok" : verdict === "fail" ? "danger" : "warm"}>{verdict}</Badge>}
        {typeof data.passed === "boolean" && <Badge tone={data.passed ? "ok" : "danger"}>{data.passed ? "passed" : "failed"}</Badge>}
      </div>
      {scores.length > 0 && <ScoreTable scores={scores} caption={`${title} suite scores`} />}
      {deltas.length > 0 && (
        <Table caption={`${title} per-suite deltas`}>
          <THead><Tr><Th>Suite</Th><Th>Baseline</Th><Th>Candidate</Th><Th>Delta</Th><Th>Regressed items</Th><Th>Improved items</Th></Tr></THead>
          <TBody>
            {deltas.map((d, i) => (
              <Tr key={String(d.suite_key ?? i)}>
                <Td className="font-mono text-xs">{String(d.suite_key)}</Td>
                <Td className="tabular-nums">{num(d.score_a)}</Td><Td className="tabular-nums">{num(d.score_b)}</Td>
                <Td className={`tabular-nums ${typeof d.delta === "number" ? (d.delta < 0 ? "text-danger" : d.delta > 0 ? "text-ok" : "") : ""}`}>{typeof d.delta === "number" ? `${d.delta > 0 ? "+" : ""}${num(d.delta)}` : "n/a"}</Td>
                <Td className="tabular-nums">{Array.isArray(d.regressed_items) ? d.regressed_items.length : 0}</Td>
                <Td className="tabular-nums">{Array.isArray(d.improved_items) ? d.improved_items.length : 0}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      {reasons.length > 0 && <ul className="list-disc pl-5 text-xs text-muted">{reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>}
      {notes.length > 0 && <ul className="list-disc pl-5 text-xs text-muted">{notes.map((r, i) => <li key={i}>{r}</li>)}</ul>}
      {scores.length === 0 && deltas.length === 0 && Object.keys(scalar).length > 0 && <Metrics data={scalar} />}
      <Json value={data} />
    </section>
  );
}
