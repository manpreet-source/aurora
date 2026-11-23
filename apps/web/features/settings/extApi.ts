/** Endpoints and types for the settings/security extension (MFA, sessions, notifications, backups, lockouts).
 *  Mirrors backend/aurora/contracts/{auth,notifications,backups}.py; paths are relative to /api/v1. */
import { apiClient } from "@/lib/api/client";
import type { Page } from "@/lib/api/types";

type Sig = AbortSignal | undefined;
const enc = encodeURIComponent;

export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";
export type Severity = "info" | "warning" | "critical";

export interface MfaStatus { enabled: boolean; recovery_codes_remaining: number; enrolled_at: string | null }
export interface MfaEnroll { secret: string; otpauth_uri: string; issuer: string }
export interface MfaVerifyOut { enabled: boolean; recovery_codes: string[] }
export interface SessionInfo {
  id: string; created_at: string; last_used_at: string | null; expires_at: string;
  user_agent: string | null; ip: string | null; current: boolean; revoked: boolean;
}
export interface Lockout { id: string; email: string | null; ip: string | null; failures: number; locked_until: string | null; last_failure_at: string | null }

export const NOTIFICATION_KINDS = [
  "approval_requested", "approval_decided", "task_failed", "security_finding", "learning_report",
  "evolution_proposal", "review_requested", "backup", "system", "password_reset",
] as const;
export type NotificationKind = (typeof NOTIFICATION_KINDS)[number];
export interface ChannelPref { in_app: boolean; webhook: boolean }
export interface Preferences { channels: Record<string, ChannelPref>; min_severity: Severity }
export interface Webhook {
  id: string; url: string; kinds: NotificationKind[]; enabled: boolean; has_secret: boolean; description: string;
  last_status: string | null; last_attempt_at: string | null; created_at: string;
}
export interface WebhookCreate { url: string; secret: string; kinds: NotificationKind[]; description: string }
export interface WebhookTest { status: string; http_status: number | null; detail: string }

export interface Backup {
  id: string; label: string; kind: "sqlite" | "postgres"; status: "running" | "completed" | "failed" | "verified" | "deleted";
  encrypted: boolean; size_bytes: number | null; sha256: string | null; table_counts: Record<string, number>;
  availability: Availability; error: string | null; created_by: string | null; created_at: string; verified_at: string | null;
}
export interface BackupVerify { backup_id: string; ok: boolean; expected_counts: Record<string, number>; restored_counts: Record<string, number>; mismatches: Record<string, [number, number]>; detail: string }
export interface RestoreOut { backup_id: string; target: string; restored_path: string | null; restored_counts: Record<string, number>; ok: boolean; detail: string }
export interface Retention { keep_last: number; keep_days: number | null }
export interface RotateOut { deleted: string[]; kept: number }

export const extApi = {
  mfa: (s?: Sig) => apiClient.get<MfaStatus>("/auth/mfa", undefined, s),
  mfaEnroll: () => apiClient.post<MfaEnroll>("/auth/mfa/enroll"),
  mfaVerify: (code: string) => apiClient.post<MfaVerifyOut>("/auth/mfa/verify", { code }),
  mfaDisable: (password: string, code: string) => apiClient.post<void>("/auth/mfa/disable", { password, code }),
  mfaRecovery: (code: string) => apiClient.post<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes", { code }),
  forgot: (email: string) => apiClient.post<{ ok: boolean }>("/auth/password/forgot", { email }),
  reset: (token: string, new_password: string) => apiClient.post<void>("/auth/password/reset", { token, new_password }),
  sessions: (s?: Sig) => apiClient.get<SessionInfo[]>("/auth/sessions", undefined, s),
  revokeSession: (id: string) => apiClient.delete(`/auth/sessions/${enc(id)}`),
  userSessions: (id: string, s?: Sig) => apiClient.get<SessionInfo[]>(`/users/${enc(id)}/sessions`, undefined, s),
  revokeAll: (id: string) => apiClient.post<void>(`/users/${enc(id)}/sessions/revoke-all`),
  lockouts: (s?: Sig) => apiClient.get<Lockout[]>("/auth/lockouts", undefined, s),
  clearLockout: (id: string) => apiClient.post<void>(`/auth/lockouts/${enc(id)}/clear`),

  prefs: (s?: Sig) => apiClient.get<Preferences>("/notifications/preferences", undefined, s),
  savePrefs: (b: { channels: Record<string, ChannelPref>; min_severity: Severity }) => apiClient.put<Preferences>("/notifications/preferences", b),
  webhooks: (s?: Sig) => apiClient.get<Webhook[]>("/notifications/webhooks", undefined, s),
  createWebhook: (b: WebhookCreate) => apiClient.post<Webhook>("/notifications/webhooks", b),
  deleteWebhook: (id: string) => apiClient.delete(`/notifications/webhooks/${enc(id)}`),
  testWebhook: (id: string) => apiClient.post<WebhookTest>(`/notifications/webhooks/${enc(id)}/test`),

  backups: (s?: Sig) => apiClient.get<Page<Backup>>("/backups", { limit: 50 }, s),
  createBackup: (b: { label: string; kind: "sqlite" | "postgres"; encrypt: boolean }) => apiClient.post<Backup>("/backups", b),
  verifyBackup: (id: string) => apiClient.post<BackupVerify>(`/backups/${enc(id)}/verify`),
  restoreBackup: (id: string, b: { target: "scratch" | "in_place"; approval_id?: string | null }) => apiClient.post<RestoreOut>(`/backups/${enc(id)}/restore`, b),
  deleteBackup: (id: string) => apiClient.delete(`/backups/${enc(id)}`),
  retention: (s?: Sig) => apiClient.get<Retention>("/backups/retention", undefined, s),
  saveRetention: (b: Retention) => apiClient.put<Retention>("/backups/retention", b),
  rotate: () => apiClient.post<RotateOut>("/backups/rotate"),
};

export const AVAIL_NOTE: Record<Availability, string> = {
  available: "available", simulation: "simulation", unverified: "unverified (never run against the real system)",
  not_configured: "not configured", unavailable: "unavailable",
};
