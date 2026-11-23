"use client";
import { refreshViaFetch } from "@/lib/api/session";
import { CSRF_COOKIE } from "./guard";

const BASE = "/api/v1/auth";

export interface SessionUser {
  id: string;
  tenant_id: string;
  email: string;
  display_name: string;
  roles: string[];
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}
export interface Session {
  user: SessionUser;
  tenant: { id: string; name: string; [k: string]: unknown };
  permissions: string[];
  expires_at: string;
  csrf_token: string;
}
export interface RegisterInput {
  email: string;
  password: string;
  display_name: string;
  tenant_name: string;
}

export class AuthError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null,
    readonly retryAfter: number | null = null,
    readonly fieldErrors: Record<string, string> = {},
  ) {
    super(message);
    this.name = "AuthError";
  }
}

function csrf(): string | null {
  const m = document.cookie.split("; ").find((c) => c.startsWith(`${CSRF_COOKIE}=`));
  return m ? decodeURIComponent(m.slice(CSRF_COOKIE.length + 1)) : null;
}

async function call<T>(path: string, method: "GET" | "POST", body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const t = csrf();
    if (t) headers["X-CSRF-Token"] = t;
  }
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      credentials: "include",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new AuthError(0, "network_error", "Cannot reach the Aurora API. Check that the backend is running.", null);
  }
  if (res.status === 204) return undefined as T;
  const requestId = res.headers.get("X-Request-ID");
  let payload: unknown = null;
  try {
    payload = await res.json();
  } catch {
    /* non-JSON body: handled below via status */
  }
  if (!res.ok) {
    const e = (payload as { error?: { code?: string; message?: string; details?: { errors?: { loc?: unknown[]; msg?: string }[] } | null } } | null)?.error;
    const fieldErrors: Record<string, string> = {};
    for (const it of e?.details?.errors ?? []) {
      const key = String(it.loc?.[it.loc.length - 1] ?? "");
      if (key && it.msg) fieldErrors[key] = it.msg;
    }
    const ra = Number(res.headers.get("Retry-After"));
    throw new AuthError(
      res.status,
      e?.code ?? "unknown_error",
      e?.message ?? `Request failed (HTTP ${res.status}).`,
      requestId,
      Number.isFinite(ra) && ra > 0 ? ra : null,
      fieldErrors,
    );
  }
  return payload as T;
}

export const login = (email: string, password: string, mfa_code?: string) =>
  call<Session>("/login", "POST", mfa_code ? { email, password, mfa_code } : { email, password });
export const register = (input: RegisterInput) => call<Session>("/register", "POST", input);
export const forgotPassword = (email: string) => call<unknown>("/password/forgot", "POST", { email });
export const resetPassword = (token: string, new_password: string) =>
  call<void>("/password/reset", "POST", { token, new_password });
export const logout = () => call<void>("/logout", "POST");
/** Returns null when unauthenticated (401); other failures throw. */
export async function me(): Promise<Session | null> {
  try {
    return await call<Session>("/me", "GET");
  } catch (e) {
    if (!(e instanceof AuthError && e.status === 401)) throw e;
    // The 15-minute access cookie may simply have expired while the refresh session is still valid.
    if (!(await refreshViaFetch(csrf()))) return null;
    try {
      return await call<Session>("/me", "GET");
    } catch (e2) {
      if (e2 instanceof AuthError && e2.status === 401) return null;
      throw e2;
    }
  }
}

/** Human-readable message for a failed auth call, including request id for support. */
export function describeAuthError(e: unknown): string {
  if (!(e instanceof AuthError)) return "Unexpected error. Please try again.";
  let msg = e.message;
  if (e.code === "rate_limited" && e.retryAfter) msg = `Too many failed attempts. Try again in ${Math.ceil(e.retryAfter / 60)} min.`;
  else if (e.code === "mfa_required") msg = "Enter the one-time code from your authenticator app, or a recovery code.";
  else if (e.code === "mfa_invalid") msg = "That code was not accepted. Try again or use a recovery code.";
  else if (e.status === 401 && e.code === "unauthorized") msg = "Invalid email or password.";
  return e.requestId ? `${msg} (request ${e.requestId})` : msg;
}
