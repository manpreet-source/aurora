"use client";

import { can } from "@/lib/api/permissions";
import { usePathname } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { UnreadBadge } from "@/features/notifications";
import { ModelBadge } from "./ModelBadge";
import { navLabel } from "./nav";
import { StopSwitch } from "./StopSwitch";
import type { ShellData } from "./useShellData";

export function Topbar({
  data,
  navOpen,
  panelOpen,
  onToggleNav,
  onTogglePanel,
  onSignOut,
}: {
  data: ShellData;
  navOpen: boolean;
  panelOpen: boolean;
  onToggleNav: () => void;
  onTogglePanel: () => void;
  onSignOut: () => void;
}) {
  const pathname = usePathname();
  const me = data.me.data;
  const canStop = can(me?.permissions, "security:stop");
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-bg/80 px-4 backdrop-blur">
      <Button size="sm" variant="ghost" className="lg:hidden" aria-expanded={navOpen} aria-controls="app-sidebar" onClick={onToggleNav}>
        Menu
      </Button>
      <p className="min-w-0 flex-1 truncate text-sm font-medium">{navLabel(pathname)}</p>
      <div className="hidden sm:block"><ModelBadge models={data.models} /></div>
      <StopSwitch stop={data.stop} canStop={canStop} onChanged={data.refresh} />
      <Button size="sm" variant="ghost" className="xl:hidden" aria-expanded={panelOpen} aria-controls="app-panel" onClick={onTogglePanel}>
        Activity
      </Button>
      {data.me.error ? (
        <span className="hidden text-xs text-warm md:inline" title={data.me.error.message}>Identity unavailable</span>
      ) : me ? (
        <span className="hidden max-w-40 truncate text-xs text-muted md:inline" title={`${me.user.email} · ${me.tenant.name}`}>{me.user.display_name}</span>
      ) : null}
      <UnreadBadge />
      <Button size="sm" variant="ghost" onClick={onSignOut}>Sign out</Button>
    </header>
  );
}
