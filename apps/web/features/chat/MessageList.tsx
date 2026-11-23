"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Badge, Button } from "@/components/ui";
import { useToast } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import type { MessageOut } from "@/lib/api/types";
import { chatApi, errorInfo } from "./api";
import { splitBlocks } from "./blocks";

function Content({ text }: { text: string }) {
  const toast = useToast();
  return (
    <div className="space-y-3 text-sm leading-relaxed">
      {splitBlocks(text).map((b, i) =>
        b.kind === "text" ? (
          <p key={i} className="whitespace-pre-wrap break-words">
            {b.text.trim() === "" ? null : b.text.replace(/^\n+|\n+$/g, "")}
          </p>
        ) : (
          <div key={i} className="overflow-hidden rounded-lg border border-line bg-bg">
            <div className="flex items-center justify-between border-b border-line px-3 py-1 text-[11px] text-muted">
              <span>{b.lang || "code"}</span>
              <button
                type="button"
                className="rounded px-1.5 py-0.5 hover:bg-white/8 hover:text-text"
                onClick={() => copyText(b.text, toast.toast)}
              >
                Copy code
              </button>
            </div>
            <pre className="overflow-x-auto p-3 font-mono text-xs"><code>{b.text}</code></pre>
          </div>
        ),
      )}
    </div>
  );
}

async function copyText(text: string, toast: (m: string, t?: "info" | "ok" | "error") => void) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied to clipboard", "ok");
  } catch {
    toast("Copy failed: clipboard access was denied by the browser.", "error");
  }
}

function Sources({ ids }: { ids: string[] }) {
  const [names, setNames] = useState<Record<string, string>>({});
  useEffect(() => {
    let cancelled = false;
    ids.forEach((id) =>
      chatApi
        .getUpload(id)
        .then((u) => !cancelled && setNames((n) => ({ ...n, [id]: u.filename })))
        .catch((e) => !cancelled && setNames((n) => ({ ...n, [id]: `unavailable (${errorInfo(e).message})` }))),
    );
    return () => {
      cancelled = true;
    };
  }, [ids]);
  return (
    <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Attached sources">
      {ids.map((id) => (
        <li key={id}>
          <Badge>{names[id] ?? "loading…"}</Badge>
        </li>
      ))}
    </ul>
  );
}

function MessageItem({
  m,
  busy,
  onRetry,
  onFeedback,
}: {
  m: MessageOut;
  busy: boolean;
  onRetry: (id: string) => void;
  onFeedback: (id: string, rating: "up" | "down") => void;
}) {
  const { toast } = useToast();
  const user = m.role === "user";
  const streaming = m.status === "streaming";
  const pending = m.id.startsWith("pending-");
  const canAct = !pending && !streaming;
  return (
    <article
      className={cn("flex", user ? "justify-end" : "justify-start")}
      aria-label={user ? "Your message" : "Aurora reply"}
    >
      <div className={cn("max-w-[min(48rem,100%)] rounded-2xl border px-4 py-3", user ? "border-accent/25 bg-accent/10" : "border-line bg-white/3")}>
        <header className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
          <span className="font-medium text-text">{user ? "You" : m.role === "assistant" ? "Aurora" : m.role}</span>
          {!user && m.model_name && <span>{m.model_name}</span>}
          {m.simulated && <Badge tone="warm" title="Output from the deterministic local fallback, not a language model">simulated</Badge>}
          {m.status === "stopped" && <Badge tone="warm">stopped</Badge>}
          {m.status === "error" && <Badge tone="danger">error</Badge>}
          {streaming && <Badge tone="accent">generating</Badge>}
          {!pending && <time dateTime={m.created_at}>{formatDateTime(m.created_at)}</time>}
        </header>
        {m.content ? <Content text={m.content} /> : streaming ? <p className="text-sm text-muted animate-aurora-pulse">Waiting for the first token…</p> : <p className="text-sm text-muted">(empty)</p>}
        {m.status === "error" && <p className="mt-2 text-xs text-danger">Generation failed; the partial reply above was saved.</p>}
        {m.attachments.length > 0 && <Sources ids={m.attachments} />}
        {canAct && (
          <footer className="mt-2 flex flex-wrap items-center gap-1">
            <Button size="sm" variant="ghost" onClick={() => copyText(m.content, toast)} disabled={!m.content}>
              Copy
            </Button>
            {m.role === "assistant" && (
              <>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => onRetry(m.id)}>
                  Retry
                </Button>
                <Button size="sm" variant="ghost" aria-pressed={m.feedback === "up"} className={cn(m.feedback === "up" && "text-ok")} onClick={() => onFeedback(m.id, "up")}>
                  Helpful
                </Button>
                <Button size="sm" variant="ghost" aria-pressed={m.feedback === "down"} className={cn(m.feedback === "down" && "text-danger")} onClick={() => onFeedback(m.id, "down")}>
                  Not helpful
                </Button>
              </>
            )}
            {m.completion_tokens != null && <span className="ml-auto text-[11px] text-muted">{m.prompt_tokens ?? 0} in / {m.completion_tokens} out tokens</span>}
          </footer>
        )}
      </div>
    </article>
  );
}

export function MessageList({
  messages,
  busy,
  onRetry,
  onFeedback,
  trailing,
  trailingKey,
}: {
  messages: MessageOut[];
  busy: boolean;
  onRetry: (id: string) => void;
  onFeedback: (id: string, rating: "up" | "down") => void;
  /** Extra items (agent turns) rendered after the messages. */
  trailing?: ReactNode;
  trailingKey?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const last = messages[messages.length - 1];

  useEffect(() => {
    const el = ref.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [messages.length, last?.content, trailingKey]);

  return (
    <div
      ref={ref}
      role="log"
      aria-label="Conversation"
      aria-busy={busy}
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      }}
      className="min-h-0 flex-1 space-y-4 overflow-y-auto px-3 py-4 sm:px-6"
    >
      {messages.map((m) => (
        <MessageItem key={m.id} m={m} busy={busy} onRetry={onRetry} onFeedback={onFeedback} />
      ))}
      {trailing}
    </div>
  );
}
