"use client";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { notificationsApi } from "./api";

/** Unread count for badges (polls; pauses while the tab is hidden). `count` is null until known or on error. */
export function useUnreadCount(intervalMs = 30_000) {
  const r = usePolling((s) => notificationsApi.unreadCount(s), { intervalMs });
  return { count: r.data?.unread ?? null, error: r.error, loading: r.loading, refetch: r.refetch };
}
