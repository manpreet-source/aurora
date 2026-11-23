/**
 * Browser-wide helpers shared by every API layer: one in-flight /auth/refresh at a time (the backend rotates
 * refresh tokens and revokes the family on reuse) and a single login redirect that cannot loop on stale cookies.
 */
let inflight: Promise<boolean> | null = null;

/** Runs `doRefresh` unless a refresh is already in flight; concurrent callers share its result. */
export function singleFlightRefresh(doRefresh: () => Promise<boolean>): Promise<boolean> {
  inflight ??= (async () => {
    try {
      return await doRefresh();
    } catch {
      return false; // transport failure: callers fall through to their original 401
    } finally {
      queueMicrotask(() => {
        inflight = null;
      });
    }
  })();
  return inflight;
}

/** Default refresh implementation for layers that do not own a fetch injection point. */
export function refreshViaFetch(csrfToken: string | null): Promise<boolean> {
  return singleFlightRefresh(async () => {
    const r = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      credentials: "include",
      headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {},
    });
    return r.ok;
  });
}

/** Redirect to /login with `reason=session_expired` so the login page renders instead of bouncing back. */
export function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  const p = window.location.pathname;
  if (p.startsWith("/login") || p.startsWith("/register")) return;
  const next = encodeURIComponent(p + window.location.search);
  window.location.assign(`/login?reason=session_expired&next=${next}`);
}
