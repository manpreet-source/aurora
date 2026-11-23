"use client";

import { Badge, ErrorState } from "@/components/ui";
import { toErrorInfo, type IdeaStage } from "./api";
import { STAGE } from "./util";

export function ErrorBox({ error, title, onRetry }: { error: unknown; title?: string; onRetry?: () => void }) {
  const e = toErrorInfo(error);
  const denied = e.status === 403;
  const unavailable = e.status === 503;
  return (
    <ErrorState
      title={title ?? (denied ? "Not permitted" : unavailable ? "Unavailable" : "Request failed")}
      message={denied ? "Your role does not include the permission this needs." : e.message}
      requestId={e.requestId}
      onRetry={denied ? undefined : onRetry}
    />
  );
}

export function StageBadge({ stage }: { stage: IdeaStage }) {
  const s = STAGE[stage];
  return <Badge tone={s.tone} title={s.note}>{s.label}</Badge>;
}

export function Yes({ value, yes = "Yes", no = "No" }: { value: boolean; yes?: string; no?: string }) {
  return <span className={value ? "text-ok" : "text-warm"}>{value ? yes : no}</span>;
}
