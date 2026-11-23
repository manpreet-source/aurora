"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/cn";
import { NAV_ITEMS } from "./nav";

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Primary" className="flex h-full flex-col">
      <div className="px-5 pb-6 pt-5">
        <Link href="/overview" onClick={onNavigate} className="inline-flex items-center gap-2.5 rounded-md">
          <span aria-hidden className="size-5 rounded-full bg-linear-to-br from-accent to-accent-2" />
          <span className="text-base font-semibold tracking-tight">Aurora</span>
        </Link>
      </div>
      <ul className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-4">
        {NAV_ITEMS.map((item) => {
          const active = pathname === `/${item.slug}` || pathname.startsWith(`/${item.slug}/`);
          return (
            <li key={item.slug}>
              <Link
                href={`/${item.slug}`}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center justify-between gap-2 rounded-lg px-3 py-2 text-sm transition-colors",
                  active ? "bg-white/8 text-text" : "text-muted hover:bg-white/5 hover:text-text",
                )}
              >
                <span className="flex items-center gap-2.5">
                  <span aria-hidden className={cn("size-1.5 rounded-full", active ? "bg-accent" : "bg-white/20")} />
                  {item.label}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
