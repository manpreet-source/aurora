/** Thin facade over the shared client in apps/web/lib/api (non-React files only) plus the endpoints it does not cover yet. */
import { apiClient, api, describeError, isApiError, newIdempotencyKey } from "@aurora/api";
import type { Page } from "@aurora/api";

export { api, apiClient, describeError, isApiError, newIdempotencyKey };
export type { Page };

export type Availability = "available" | "simulation" | "unverified" | "not_configured" | "unavailable";

export interface SessionInfoOut {
  id: string;
  created_at: string;
  last_used_at: string | null;
  expires_at: string;
  user_agent: string | null;
  ip: string | null;
  current: boolean;
  revoked: boolean;
}
export interface LockoutOut {
  id: string;
  email: string | null;
  ip: string | null;
  failures: number;
  locked_until: string | null;
  last_failure_at: string | null;
}
export type BackupStatus = "running" | "completed" | "failed" | "verified" | "deleted";
export interface BackupOut {
  id: string;
  label: string;
  kind: "sqlite" | "postgres";
  status: BackupStatus;
  encrypted: boolean;
  size_bytes: number | null;
  sha256: string | null;
  table_counts: Record<string, number>;
  availability: Availability;
  error: string | null;
  created_by: string | null;
  created_at: string;
  verified_at: string | null;
}
export interface BackupVerifyOut {
  backup_id: string;
  ok: boolean;
  expected_counts: Record<string, number>;
  restored_counts: Record<string, number>;
  mismatches: Record<string, [number, number]>;
  detail: string;
}
export interface RestoreOut {
  backup_id: string;
  target: string;
  restored_path: string | null;
  restored_counts: Record<string, number>;
  ok: boolean;
  detail: string;
}
export interface RetentionOut {
  keep_last: number;
  keep_days: number | null;
}
export interface RotateOut {
  deleted: string[];
  kept: number;
}

const enc = encodeURIComponent;
const c = apiClient;

export const extra = {
  sessions: (userId: string, s?: AbortSignal) => c.get<SessionInfoOut[]>(`/users/${enc(userId)}/sessions`, undefined, s),
  revokeAll: (userId: string) => c.post<void>(`/users/${enc(userId)}/sessions/revoke-all`),
  lockouts: (s?: AbortSignal) => c.get<LockoutOut[]>("/auth/lockouts", undefined, s),
  clearLockout: (id: string) => c.post<void>(`/auth/lockouts/${enc(id)}/clear`),
  backups: {
    list: (q: { limit?: number; cursor?: string | null; status?: string }, s?: AbortSignal) =>
      c.get<Page<BackupOut>>("/backups", q, s),
    create: (b: { label: string; kind: "sqlite" | "postgres"; encrypt: boolean }) => c.post<BackupOut>("/backups", b),
    verify: (id: string) => c.post<BackupVerifyOut>(`/backups/${enc(id)}/verify`),
    restore: (id: string) => c.post<RestoreOut>(`/backups/${enc(id)}/restore`, { target: "scratch" }),
    remove: (id: string) => c.delete(`/backups/${enc(id)}`),
    retention: (s?: AbortSignal) => c.get<RetentionOut>("/backups/retention", undefined, s),
    setRetention: (b: { keep_last: number; keep_days: number | null }) => c.put<RetentionOut>("/backups/retention", b),
    rotate: () => c.post<RotateOut>("/backups/rotate"),
  },
};
