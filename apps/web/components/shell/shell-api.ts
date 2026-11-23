/**
 * Minimal read/write client used only by the shell (identity, STOP, panel data).
 * Feature pages use lib/api/**; this stays independent so the shell never blocks on it.
 * Same rules as the contract: credentials included, CSRF header on unsafe methods, one refresh retry on 401.
 */
export class ShellApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null,
  ) {
    super(message);
    this.name = "ShellApiError";
  }
}

import { redirectToLogin, refreshViaFetch } from "@/lib/api/session";

const BASE = "/api/v1";

function csrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const m = document.cookie.match(/(?:^|;\s*)aurora_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]!) : null;
}

async function toError(res: Response): Promise<ShellApiError> {
  let code = "http_error";
  let message = `Request failed (${res.status})`;
  let requestId = res.headers.get("X-Request-ID");
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string; request_id?: string } };
    if (body.error) {
      code = body.error.code ?? code;
      message = body.error.message ?? message;
      requestId = body.error.request_id ?? requestId;
    }
  } catch {
    // Non-JSON error body: keep the generic message; status and request id still identify it.
  }
  return new ShellApiError(res.status, code, message, requestId);
}

export async function shellRequest<T>(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}, retried = false): Promise<T> {
  const method = init.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const t = csrfToken();
    if (t) headers["X-CSRF-Token"] = t;
  }
  const res = await fetch(BASE + path, {
    method,
    headers,
    credentials: "include",
    signal: init.signal,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
  });
  if (res.status === 401 && !retried && !path.startsWith("/auth/")) {
    if (await refreshViaFetch(csrfToken())) return shellRequest<T>(path, init, true);
    redirectToLogin();
  }
  if (!res.ok) throw await toError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Subset of contract schemas the shell reads (mirrors backend/aurora/contracts). */
export interface ShellMe {
  user: { id: string; email: string; display_name: string; roles: string[] };
  tenant: { id: string; name: string; slug: string };
  permissions: string[];
}
export interface ShellTask {
  id: string;
  kind: string;
  title: string;
  status: "queued" | "running" | "waiting_approval" | "paused" | "succeeded" | "failed" | "cancelled" | "interrupted";
  progress: number;
  updated_at: string;
}
export interface ShellApproval {
  id: string;
  action: string;
  resource: string | null;
  risk_level: string;
  status: string;
  created_at: string;
  expires_at: string;
}
export interface ShellStop {
  active: boolean;
  scope?: string | null;
  reason?: string | null;
  engaged_at?: string | null;
}
export interface ShellModels {
  providers_total: number;
  providers_healthy: number;
  models_enabled: number;
  circuits_open: number;
  simulated_only: boolean;
}
export interface ShellPage<T> {
  items: T[];
  next_cursor: string | null;
}
