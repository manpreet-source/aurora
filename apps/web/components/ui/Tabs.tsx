"use client";

import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface TabItem {
  id: string;
  label: string;
  content: ReactNode;
}

/** Controlled tabs with WAI-ARIA roles and arrow/Home/End keys. */
export function Tabs({ items, value, onChange, label }: { items: TabItem[]; value: string; onChange: (id: string) => void; label: string }) {
  const base = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const idx = Math.max(0, items.findIndex((t) => t.id === value));

  function onKey(e: KeyboardEvent) {
    const last = items.length - 1;
    const next = e.key === "ArrowRight" ? (idx + 1) % items.length : e.key === "ArrowLeft" ? (idx - 1 + items.length) % items.length : e.key === "Home" ? 0 : e.key === "End" ? last : -1;
    if (next < 0) return;
    e.preventDefault();
    const t = items[next]!;
    onChange(t.id);
    refs.current[t.id]?.focus();
  }

  return (
    <div>
      <div role="tablist" aria-label={label} onKeyDown={onKey} className="flex gap-1 overflow-x-auto border-b border-line">
        {items.map((t) => {
          const selected = t.id === items[idx]?.id;
          return (
            <button
              key={t.id}
              ref={(el) => { refs.current[t.id] = el; }}
              role="tab"
              id={`${base}-t-${t.id}`}
              aria-selected={selected}
              aria-controls={`${base}-p-${t.id}`}
              tabIndex={selected ? 0 : -1}
              type="button"
              onClick={() => onChange(t.id)}
              className={cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm transition-colors", selected ? "border-accent text-text" : "border-transparent text-muted hover:text-text")}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      {items.map((t) => (
        <div key={t.id} role="tabpanel" id={`${base}-p-${t.id}`} aria-labelledby={`${base}-t-${t.id}`} hidden={t.id !== items[idx]?.id} className="pt-4">
          {t.id === items[idx]?.id && t.content}
        </div>
      ))}
    </div>
  );
}
