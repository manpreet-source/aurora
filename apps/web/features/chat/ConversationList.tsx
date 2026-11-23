"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge, Button, EmptyState, ErrorState, Input, LoadingState } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatRelative } from "@/lib/format";
import type { ConversationOut, SearchHit } from "@/lib/api/types";
import { chatApi, errorInfo } from "./api";
import { parseSnippet } from "./snippet";

type Err = { message: string; requestId: string | null };

export function ConversationList({
  activeId,
  refreshKey,
  onSelect,
  onNew,
}: {
  activeId: string | null;
  refreshKey: number;
  onSelect: (id: string) => void;
  onNew: () => void;
}) {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [archived, setArchived] = useState(false);
  const [items, setItems] = useState<ConversationOut[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState<Err | null>(null);
  const [more, setMore] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    const run = debounced
      ? chatApi.search(debounced).then((p) => {
          if (!cancelled) {
            setHits(p.items);
            setItems(null);
          }
        })
      : chatApi.listConversations({ archived }).then((p) => {
          if (!cancelled) {
            setItems(p.items);
            setNext(p.next_cursor);
            setHits(null);
          }
        });
    run.catch((e) => !cancelled && setError(errorInfo(e)));
    return () => {
      cancelled = true;
    };
  }, [debounced, archived, refreshKey, attempt]);

  const loadMore = useCallback(async () => {
    if (!next) return;
    setMore(true);
    try {
      const p = await chatApi.listConversations({ archived, cursor: next });
      setItems((xs) => [...(xs ?? []), ...p.items]);
      setNext(p.next_cursor);
    } catch (e) {
      setError(errorInfo(e));
    } finally {
      setMore(false);
    }
  }, [archived, next]);

  const sorted = items ? [...items].sort((a, b) => Number(b.pinned) - Number(a.pinned)) : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="space-y-2 p-3">
        <Button variant="primary" className="w-full" onClick={onNew}>
          New conversation
        </Button>
        <Input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search messages"
          aria-label="Search conversations and messages"
        />
        {!debounced && (
          <label className="flex items-center gap-2 text-xs text-muted">
            <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} className="accent-accent" />
            Show archived
          </label>
        )}
      </div>
      <nav aria-label="Conversations" className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {error ? (
          <ErrorState title="Could not load conversations" message={error.message} requestId={error.requestId} onRetry={() => setAttempt((n) => n + 1)} />
        ) : hits ? (
          hits.length === 0 ? (
            <EmptyState title="No matches" description={`Nothing found for “${debounced}”.`} />
          ) : (
            <ul className="space-y-1">
              {hits.map((h) => (
                <li key={h.message_id}>
                  <button
                    type="button"
                    onClick={() => onSelect(h.conversation_id)}
                    className="w-full rounded-lg px-3 py-2 text-left hover:bg-white/6"
                  >
                    <span className="block truncate text-sm text-text">{h.conversation_title}</span>
                    <span className="mt-0.5 line-clamp-2 text-xs text-muted">
                      {parseSnippet(h.snippet).map((p, i) =>
                        p.mark ? (
                          <mark key={i} className="rounded bg-accent/25 px-0.5 text-text">
                            {p.text}
                          </mark>
                        ) : (
                          <span key={i}>{p.text}</span>
                        ),
                      )}
                    </span>
                    <span className="mt-0.5 block text-[11px] text-muted">
                      {h.role} · {formatRelative(h.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : sorted === null ? (
          <LoadingState label="Loading conversations" lines={5} className="p-2" />
        ) : sorted.length === 0 ? (
          <EmptyState title={archived ? "No archived conversations" : "No conversations yet"} description={archived ? undefined : "Send a message to start one."} />
        ) : (
          <>
            <ul className="space-y-1">
              {sorted.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(c.id)}
                    aria-current={c.id === activeId ? "page" : undefined}
                    className={cn("w-full rounded-lg px-3 py-2 text-left transition-colors hover:bg-white/6", c.id === activeId && "bg-white/8 ring-1 ring-accent/30")}
                  >
                    <span className="flex items-center gap-2">
                      <span className="min-w-0 flex-1 truncate text-sm text-text">{c.title || "Untitled"}</span>
                      {c.pinned && <Badge tone="accent">pinned</Badge>}
                    </span>
                    <span className="block text-[11px] text-muted">
                      {c.message_count} {c.message_count === 1 ? "message" : "messages"} · {formatRelative(c.last_message_at ?? c.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {next && (
              <Button variant="ghost" size="sm" className="mt-2 w-full" loading={more} onClick={loadMore}>
                Load more
              </Button>
            )}
          </>
        )}
      </nav>
    </div>
  );
}
