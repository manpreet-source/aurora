import type { ReactNode } from "react";

export const inputCls =
  "w-full rounded-lg border border-white/10 bg-bg-2 px-3 py-2.5 text-sm text-text placeholder:text-muted/70 outline-none focus-visible:ring-2 focus-visible:ring-accent aria-[invalid=true]:border-warm";
export const buttonCls =
  "w-full rounded-lg bg-gradient-to-r from-accent to-accent-2 px-4 py-2.5 text-sm font-medium text-bg focus-visible:ring-2 focus-visible:ring-accent-3 focus-visible:outline-none disabled:opacity-60 disabled:cursor-not-allowed";

export function AuthCard({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <section aria-labelledby="auth-title" className="w-full max-w-sm rounded-2xl border border-white/10 bg-surface/80 p-8">
      <p className="text-xs uppercase tracking-[0.2em] text-muted">Aurora</p>
      <h1 id="auth-title" className="mt-2 text-xl font-semibold text-text">{title}</h1>
      <p className="mt-1 mb-6 text-sm text-muted">{subtitle}</p>
      {children}
    </section>
  );
}

export function Field({ id, label, error, children }: { id: string; label: string; error?: string; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm text-muted">{label}</label>
      {children}
      {error ? <p id={`${id}-err`} className="text-xs text-warm">{error}</p> : null}
    </div>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return <p role="alert" className="rounded-lg border border-warm/40 bg-warm/10 px-3 py-2 text-sm text-warm">{message}</p>;
}
