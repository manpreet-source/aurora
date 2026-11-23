import type { BadgeTone } from "@/components/ui";
import type { NotificationKind, NotificationOut, Severity } from "./types";

export const KIND_LABEL: Record<NotificationKind, string> = {
  approval_requested: "Approval requested",
  approval_decided: "Approval decided",
  task_failed: "Task failed",
  security_finding: "Security finding",
  learning_report: "Learning report",
  evolution_proposal: "Evolution proposal",
  review_requested: "Review requested",
  backup: "Backup",
  system: "System",
  password_reset: "Password reset",
};

export const kindLabel = (k: string): string => (KIND_LABEL as Record<string, string>)[k] ?? k.replace(/_/g, " ");

export const severityTone = (s: Severity | string): BadgeTone => (s === "critical" ? "danger" : s === "warning" ? "warm" : "neutral");

export const isUnread = (n: NotificationOut): boolean => n.read_at === null;

/** Badge text: exact up to 99, then "99+". Null when there is nothing to show. */
export function badgeText(count: number | null | undefined): string | null {
  if (!count || count <= 0 || !Number.isFinite(count)) return null;
  return count > 99 ? "99+" : String(count);
}

/** Merge by id, keeping first-seen order; later copies replace earlier ones (fresh data wins). */
export function mergeById<T extends { id: string }>(prev: T[], next: T[]): T[] {
  const map = new Map(prev.map((p) => [p.id, p]));
  const out = [...prev];
  for (const n of next) {
    if (map.has(n.id)) out[out.findIndex((o) => o.id === n.id)] = n;
    else out.push(n);
  }
  return out;
}

/**
 * Only same-app relative paths are followed. Notification links come from event payloads and are
 * untrusted: absolute URLs, protocol-relative URLs and backslash tricks are refused.
 */
export function safeInternalLink(link: string | null | undefined): string | null {
  if (!link) return null;
  if (!link.startsWith("/") || link.startsWith("//") || link.includes("\\")) return null;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f]/.test(link)) return null;
  return link;
}

/** Preference value for a kind; missing = defaults (in_app on, webhook off), per contract. */
export function channelFor(channels: Record<string, { in_app: boolean; webhook: boolean }>, kind: string) {
  return channels[kind] ?? { in_app: true, webhook: false };
}
