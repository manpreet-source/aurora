"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, EmptyState, ErrorState, LoadingState, useToast } from "@/components/ui";
import { describeError, isApiError } from "@/lib/api/errors";
import { useCursorList } from "@/lib/api/hooks/use-cursor-list";
import { formatRelative } from "@/lib/format";
import { notificationsApi } from "./api";
import { NOTIFICATION_KINDS, type NotificationKind, type NotificationOut } from "./types";
import { isUnread, kindLabel, safeInternalLink, severityTone } from "./logic";

const PAGE = 25;
const POLL_MS = 30_000;

export function InboxTab({ onChanged }: { onChanged: () => void }) {
  const { toast } = useToast();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [kind, setKind] = useState<NotificationKind | "">("");
  const [busy, setBusy] = useState<string | null>(null);
  const [readAllBusy, setReadAllBusy] = useState(false);
  const list = useCursorList<NotificationOut>(
    (cursor, signal) => notificationsApi.list({ limit: PAGE, cursor, unread: unreadOnly || undefined, kind: kind || undefined }, signal),
    (n) => n.id,
    [unreadOnly, kind],
  );
  const { reload } = list;
  const [local, setLocal] = useState<Record<string, string>>({});
  useEffect(() => setLocal({}), [list.items]);

  // Refresh the first page periodically while visible, so new notifications appear without a manual reload.
  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === "visible") void reload(); }, POLL_MS);
    return () => clearInterval(id);
  }, [reload]);

  const readAt = (n: NotificationOut): string | null => local[n.id] ?? n.read_at;

  const markRead = useCallback(async (n: NotificationOut) => {
    setBusy(n.id);
    try {
      const updated = await notificationsApi.markRead(n.id);
      setLocal((p) => ({ ...p, [n.id]: updated.read_at ?? new Date().toISOString() }));
      onChanged();
    } catch (e) {
      toast(`Could not mark as read. ${describeError(e)}`, "error");
    } finally {
      setBusy(null);
    }
  }, [onChanged, toast]);

  const readAll = async () => {
    setReadAllBusy(true);
    try {
      await notificationsApi.readAll();
      onChanged();
      await reload();
      toast("All notifications marked as read.", "ok");
    } catch (e) {
      toast(`Could not mark all as read. ${describeError(e)}`, "error");
    } finally {
      setReadAllBusy(false);
    }
  };

  const unreadShown = list.items.filter((n) => readAt(n) === null).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
          Unread only
        </label>
        <div>
          <label htmlFor="notif-kind" className="block text-xs text-muted">Type</label>
          <select id="notif-kind" value={kind} onChange={(e) => setKind(e.target.value as NotificationKind | "")} className="h-9 rounded-lg border border-line-strong bg-bg-2 px-2 text-sm">
            <option value="">All types</option>
            {NOTIFICATION_KINDS.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}
          </select>
        </div>
        <div className="ml-auto">
          <Button size="sm" onClick={() => void readAll()} loading={readAllBusy} disabled={list.loading || list.items.length === 0}>Mark all as read</Button>
        </div>
      </div>

      {list.loading && list.items.length === 0 ? (
        <LoadingState label="Loading notifications" lines={4} />
      ) : list.error && list.items.length === 0 ? (
        <ErrorState title="Notifications unavailable" message={describeError(list.error)} requestId={isApiError(list.error) ? list.error.requestId : null} onRetry={() => void reload()} />
      ) : list.items.length === 0 ? (
        <EmptyState
          title={unreadOnly || kind ? "No notifications match these filters" : "Your inbox is empty"}
          description={unreadOnly || kind ? "Clear the filters to see everything." : "Approvals, failed tasks, security findings and system events addressed to you appear here."}
        />
      ) : (
        <>
          {list.error != null && <ErrorState title="Could not refresh" message={describeError(list.error)} onRetry={() => void reload()} />}
          <p className="text-xs text-muted" aria-live="polite">{list.items.length} loaded{list.hasMore ? " (more available)" : ""}, {unreadShown} unread</p>
          <ul className="divide-y divide-line overflow-hidden rounded-(--radius-card) border border-line">
            {list.items.map((n) => {
              const unread = isUnread({ ...n, read_at: readAt(n) });
              const href = safeInternalLink(n.link);
              return (
                <li key={n.id} className={unread ? "bg-accent/5" : undefined}>
                  <div className="flex flex-wrap items-start gap-3 px-4 py-3">
                    <span aria-hidden className={`mt-1.5 size-2 shrink-0 rounded-full ${unread ? "bg-accent" : "bg-transparent"}`} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className={`text-sm ${unread ? "font-semibold" : "font-medium"}`}>
                          {unread && <span className="sr-only">Unread: </span>}
                          {n.title}
                        </h3>
                        <Badge tone={severityTone(n.severity)}>{n.severity}</Badge>
                        <Badge>{kindLabel(n.kind)}</Badge>
                      </div>
                      {n.body && <p className="mt-1 whitespace-pre-wrap break-words text-sm text-muted">{n.body}</p>}
                      <p className="mt-1 text-xs text-muted">
                        <time dateTime={n.created_at}>{formatRelative(n.created_at)}</time>
                        {n.source_module && <> · {n.source_module}</>}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {href && <Link href={href} className="text-xs text-accent hover:underline">Open<span className="sr-only"> {n.title}</span></Link>}
                      {unread && (
                        <Button size="sm" variant="ghost" loading={busy === n.id} onClick={() => void markRead(n)}>
                          Mark read<span className="sr-only">: {n.title}</span>
                        </Button>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
          {list.hasMore && (
            <div className="flex justify-center">
              <Button onClick={() => void list.loadMore()} loading={list.loadingMore}>Load more</Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
