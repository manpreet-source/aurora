/** Pure route-protection logic used by proxy.ts (kept free of Next imports so it is unit-testable). */

export const ACCESS_COOKIE = "aurora_access";
export const REFRESH_COOKIE = "aurora_refresh";
export const CSRF_COOKIE = "aurora_csrf";
export const AUTH_PATHS = ["/login", "/register", "/reset-password"] as const;
export const DEFAULT_HOME = "/overview";

export type GuardDecision =
  | { action: "next" }
  | { action: "redirect"; to: string };

export function isAuthPath(pathname: string): boolean {
  return AUTH_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

/** Only same-origin relative paths are allowed as post-login targets (prevents open redirects). */
export function safeNext(raw: string | null | undefined): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return DEFAULT_HOME;
  if (isAuthPath(raw.split("?")[0] ?? raw)) return DEFAULT_HOME;
  return raw;
}

/**
 * The refresh cookie has Path=/api/v1/auth, so the browser never sends it on page navigations: the proxy can only
 * see the 15-minute access cookie, and a cookie's mere presence proves nothing (it may be stale or revoked).
 * Redirecting on that hint caused loops, so no page is redirected here. The app shell calls /auth/me (refreshing
 * once on 401, redirecting to /login?reason=session_expired on failure) and LoginForm forwards signed-in users
 * after the backend confirms the session. The backend remains the sole authority.
 */
export function decide(_input: {
  pathname: string;
  search: string;
  hasSessionCookie: boolean;
  reason: string | null;
}): GuardDecision {
  return { action: "next" };
}
