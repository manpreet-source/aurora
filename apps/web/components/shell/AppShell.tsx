"use client";

import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { ToastProvider } from "@/components/ui/Toast";
import { IntelligencePanel } from "./IntelligencePanel";
import { shellRequest } from "./shell-api";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";
import { useShellData } from "./useShellData";

/** Authenticated frame: sidebar (lg+, drawer below), topbar, main, intelligence panel (xl+, drawer below). */
export function AppShell({ children }: { children: ReactNode }) {
  const data = useShellData();
  const pathname = usePathname();
  const [navOpen, setNavOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);

  useEffect(() => {
    setNavOpen(false);
    setPanelOpen(false);
  }, [pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setNavOpen(false);
        setPanelOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await shellRequest("/auth/logout", { method: "POST" });
    } catch {
      // Logout is best effort server-side; the redirect below still leaves the app and the cookies expire.
    }
    window.location.assign("/login");
  }, []);

  const drawerOpen = navOpen || panelOpen;

  return (
    <ToastProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-bg-2 focus:px-3 focus:py-2">
        Skip to content
      </a>
      <div className="flex h-dvh overflow-hidden bg-bg">
        <div
          id="app-sidebar"
          className={cn(
            "fixed inset-y-0 left-0 z-40 w-64 border-r border-line bg-bg-2 transition-transform lg:static lg:translate-x-0",
            navOpen ? "translate-x-0" : "-translate-x-full max-lg:invisible",
          )}
        >
          <Sidebar onNavigate={() => setNavOpen(false)} />
        </div>
        {drawerOpen && (
          <div aria-hidden className="fixed inset-0 z-30 bg-bg/70 xl:hidden" onClick={() => { setNavOpen(false); setPanelOpen(false); }} />
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar
            data={data}
            navOpen={navOpen}
            panelOpen={panelOpen}
            onToggleNav={() => { setPanelOpen(false); setNavOpen((v) => !v); }}
            onTogglePanel={() => { setNavOpen(false); setPanelOpen((v) => !v); }}
            onSignOut={() => void signOut()}
          />
          {data.stop.data?.active && (
            <div role="alert" className="border-b border-danger/40 bg-danger/10 px-4 py-2 text-sm text-danger">
              STOP is active{data.stop.data.reason ? `: ${data.stop.data.reason}` : ""}. Model calls and tasks are halted.
            </div>
          )}
          <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-6 lg:p-8">
            {children}
          </main>
        </div>
        <aside
          id="app-panel"
          aria-label="Intelligence panel"
          className={cn(
            "fixed inset-y-0 right-0 z-40 w-80 max-w-[90vw] border-l border-line bg-bg-2 transition-transform xl:static xl:translate-x-0",
            panelOpen ? "translate-x-0" : "translate-x-full max-xl:invisible",
          )}
        >
          <IntelligencePanel data={data} />
        </aside>
      </div>
    </ToastProvider>
  );
}
