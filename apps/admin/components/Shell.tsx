"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { api, describeError } from "@/lib/api";
import { useQuery } from "@/lib/hooks";
import { can, type MeOut } from "@aurora/api";
import { btn, ErrorNote, Loading } from "./ui";
import { SessionProvider } from "./session";

const NAV = [
  { href: "/users", label: "Users", need: "users:read" },
  { href: "/roles", label: "Roles and permissions", need: "rbac:read" },
  { href: "/tenant", label: "Tenant", need: null },
  { href: "/audit", label: "Audit log", need: "audit:read" },
  { href: "/settings", label: "System settings", need: "settings:read" },
  { href: "/backups", label: "Backups", need: "backups:read" },
] as const;

function Frame({ me, children }: { me: MeOut; children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function logout() {
    setSigningOut(true);
    try {
      await api.auth.logout();
      router.replace("/login");
    } catch (e) {
      setErr(describeError(e));
      setSigningOut(false);
    }
  }
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[16rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-accent focus:px-3 focus:py-2 focus:text-accent-ink">
        Skip to content
      </a>
      <aside className="border-b border-line bg-bg-2 px-4 py-3 lg:sticky lg:top-0 lg:h-screen lg:overflow-y-auto lg:border-b-0 lg:border-r lg:py-6">
        <div className="mb-3 lg:mb-8">
          <p className="text-lg font-semibold tracking-tight">Aurora Admin</p>
          <p className="text-xs text-muted">Administration console</p>
        </div>
        <nav aria-label="Administration" className="-mx-1 flex gap-1 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible">
          {NAV.map((n) => {
            const active = path === n.href || path.startsWith(`${n.href}/`);
            const allowed = n.need === null || can(me.permissions, n.need);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                title={allowed ? undefined : `Requires ${n.need}`}
                className={`whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors ${
                  active ? "bg-accent/15 font-semibold text-accent" : allowed ? "text-text hover:bg-white/5" : "text-muted hover:bg-white/5"
                }`}
              >
                {n.label}
                {allowed ? null : <span className="sr-only"> (no access)</span>}
              </Link>
            );
          })}
        </nav>
        <div className="mt-4 border-t border-line pt-4 text-sm lg:mt-8">
          <p className="truncate font-medium">{me.user.display_name}</p>
          <p className="truncate text-xs text-muted">{me.user.email}</p>
          <p className="mt-1 truncate text-xs text-muted">
            {me.tenant.name} · {me.user.roles.join(", ") || "no roles"}
          </p>
          <button type="button" onClick={logout} disabled={signingOut} className={`${btn} mt-3 w-full`}>
            {signingOut ? "Signing out…" : "Sign out"}
          </button>
          {err ? <p role="alert" className="mt-2 text-xs text-danger">{err}</p> : null}
        </div>
      </aside>
      <main id="main" tabIndex={-1} className="min-w-0 px-4 py-6 sm:px-8 lg:py-8">
        {children}
      </main>
    </div>
  );
}

export function ConsoleGate({ children }: { children: ReactNode }) {
  const me = useQuery((s) => api.auth.me(s));
  // A 401 is handled by the shared client (redirect to /login of this app); this covers everything else.
  useEffect(() => {
    document.title = "Aurora Admin";
  }, []);
  if (me.loading && !me.data) return <div className="p-8"><Loading label="Checking your session" /></div>;
  if (!me.data) {
    return (
      <div className="mx-auto max-w-lg p-8">
        <ErrorNote message={me.error ?? "Could not verify your session."} onRetry={me.reload} />
      </div>
    );
  }
  return (
    <SessionProvider value={me.data}>
      <Frame me={me.data}>{children}</Frame>
    </SessionProvider>
  );
}
