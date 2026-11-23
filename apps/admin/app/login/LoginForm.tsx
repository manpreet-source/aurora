"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api, describeError, isApiError } from "@/lib/api";
import { btnPrimary, ErrorNote, Field, inputCls } from "@/components/ui";

/** Only same-origin relative paths are honoured as a post-login target. */
function safeNext(v: string | null): string {
  return v && v.startsWith("/") && !v.startsWith("//") && !v.startsWith("/login") ? v : "/users";
}

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false);
  const expired = params.get("reason") === "session_expired";

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api.auth.login({ email: String(f.get("email") ?? "").trim(), password: String(f.get("password") ?? ""), ...(String(f.get("mfa_code") ?? "").trim() ? { mfa_code: String(f.get("mfa_code")).trim() } : {}) });
      router.replace(safeNext(params.get("next")));
    } catch (err) {
      if (isApiError(err) && (err.code === "mfa_required" || err.code === "mfa_invalid")) {
        setNeedCode(true);
        setError(err.code === "mfa_required" ? "Enter the one-time code from your authenticator app, or a recovery code." : "That code was not accepted. Try again or use a recovery code.");
      } else setError(describeError(err));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-4 py-10">
      <p className="text-sm font-medium text-accent">Aurora Admin</p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight">Sign in to the console</h1>
      <p className="mt-1 mb-6 text-sm text-muted">Uses the same account and API as the Aurora workspace. Your permissions decide which sections are available.</p>
      <form onSubmit={onSubmit} className="space-y-4 rounded-2xl border border-line bg-surface/60 p-5">
        {expired ? <p role="status" className="text-sm text-muted">Your session ended. Sign in again to continue.</p> : null}
        <ErrorNote message={error} />
        <Field label="Email">{(id) => <input id={id} name="email" type="email" autoComplete="username" required className={inputCls} />}</Field>
        <Field label="Password">
          {(id) => <input id={id} name="password" type="password" autoComplete="current-password" required maxLength={256} className={inputCls} />}
        </Field>
        {needCode ? (
          <Field label="One-time or recovery code">
            {(id) => <input id={id} name="mfa_code" type="text" autoComplete="one-time-code" autoFocus required maxLength={32} className={inputCls} />}
          </Field>
        ) : null}
        <button type="submit" disabled={busy} className={`${btnPrimary} w-full`}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
