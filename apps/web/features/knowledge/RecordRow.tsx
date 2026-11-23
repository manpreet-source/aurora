import { Badge } from "@/components/ui";
import { formatRelative } from "@/lib/format";
import type { MemoryRecordOut } from "@/lib/api/types";
import { label, statusTone, truncate, trustPercent, verificationTone } from "./util";

/** One record. Content is rendered as plain text only; it is untrusted. */
export function RecordRow({ record, onOpen, extra }: { record: MemoryRecordOut; onOpen: (r: MemoryRecordOut) => void; extra?: React.ReactNode }) {
  return (
    <li className="rounded-(--radius-card) border border-line bg-surface/60 transition-colors hover:border-line-strong">
      <button type="button" onClick={() => onOpen(record)} className="block w-full p-4 text-left">
        <p className="whitespace-pre-wrap break-words text-sm text-text">{truncate(record.content, 320)}</p>
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <Badge>{label(record.kind)}</Badge>
          <Badge tone={verificationTone(record.verification)}>{label(record.verification)}</Badge>
          {record.status !== "active" && <Badge tone={statusTone(record.status)}>{record.status}</Badge>}
          <Badge>trust {trustPercent(record.trust_score)}</Badge>
          {record.shared && <Badge tone="accent">shared</Badge>}
          {record.tags.map((t) => <Badge key={t} className="font-mono">#{t}</Badge>)}
          <span className="ml-auto text-xs text-muted">source: {record.source.type} · {formatRelative(record.updated_at)}</span>
        </div>
        {record.status === "quarantined" && record.quarantine_reason && <p className="mt-2 text-xs text-danger">{record.quarantine_reason}</p>}
      </button>
      {extra}
    </li>
  );
}
