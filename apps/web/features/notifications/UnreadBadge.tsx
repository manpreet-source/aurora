"use client";
import Link from "next/link";
import { badgeText } from "./logic";
import { useUnreadCount } from "./useUnreadCount";

/** Bell-style link with a real unread count. Shows no number when the count is unknown or zero. */
export function UnreadBadge() {
  const { count, error } = useUnreadCount();
  const text = badgeText(count);
  const label = error && count === null ? "Notifications (count unavailable)" : text ? `Notifications, ${count} unread` : "Notifications";
  return (
    <Link href="/notifications" aria-label={label} className="relative inline-flex h-9 items-center gap-1.5 rounded-lg px-2.5 text-sm text-muted hover:bg-white/6 hover:text-text">
      <span aria-hidden>Inbox</span>
      {text && <span aria-hidden className="rounded-full bg-accent px-1.5 text-[11px] font-semibold leading-4 text-bg">{text}</span>}
    </Link>
  );
}
