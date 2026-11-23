/** Mirrors backend/aurora/contracts/notifications.py. */
export const NOTIFICATION_KINDS = [
  "approval_requested",
  "approval_decided",
  "task_failed",
  "security_finding",
  "learning_report",
  "evolution_proposal",
  "review_requested",
  "backup",
  "system",
  "password_reset",
] as const;
export type NotificationKind = (typeof NOTIFICATION_KINDS)[number];
export const SEVERITIES = ["info", "warning", "critical"] as const;
export type Severity = (typeof SEVERITIES)[number];

export interface NotificationOut {
  id: string;
  kind: NotificationKind;
  severity: Severity;
  title: string;
  body: string;
  link: string | null;
  source_module: string | null;
  source_ref: string | null;
  read_at: string | null;
  created_at: string;
}
export interface ChannelPref {
  in_app: boolean;
  webhook: boolean;
}
export interface PreferencesOut {
  channels: Record<string, ChannelPref>;
  min_severity: Severity;
}
export interface PreferencesIn {
  channels: Record<string, ChannelPref>;
  min_severity?: Severity | null;
}
export interface NotificationQuery {
  limit?: number;
  cursor?: string | null;
  unread?: boolean;
  kind?: NotificationKind;
}
