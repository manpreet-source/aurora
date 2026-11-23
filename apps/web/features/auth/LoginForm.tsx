"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { AuthError, describeAuthError, login, me } from "@/lib/auth/client";
import { safeNext } from "@/lib/auth/guard";
import { AuthCard, buttonCls, Field, FormError, inputCls } from "./AuthCard";

const NOTICES: Record<string, string> = {
  session_expired: "Your session ended. Sign in again to continue.",
  signed_out: "You have been signed out.",
};

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const reason = params.get("reason");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false);

  // Stale-cookie recovery: only forward if the backend confirms a live session.
  useEffect(() => {
    let live = true;
    me()
      .then((s) => {
        if (live && s) router.replace(next);
      })
      .catch(() => undefined); // backend unreachable: stay on form; submit will surface the error
    return () => {
      live = false;
    };
  }, [router, next]);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await login(String(f.get("email") ?? "").trim(), String(f.get("password") ?? ""), String(f.get("mfa_code") ?? "").trim() || undefined);
      router.replace(next);
      router.refresh();
    } catch (err) {
      if (err instanceof AuthError && (err.code === "mfa_required" || err.code === "mfa_invalid")) setNeedCode(true);
      setError(describeAuthError(err));
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Sign in" subtitle="Access your Aurora workspace.">
      <form onSubmit={onSubmit} className="space-y-4" noValidate={false}>
        {reason && NOTICES[reason] ? <p role="status" className="text-sm text-muted">{NOTICES[reason]}</p> : null}
        <FormError message={error} />
        <Field id="email" label="Email">
          <input id="email" name="email" type="email" autoComplete="username" required className={inputCls} />
        </Field>
        <Field id="password" label="Password">
          <input id="password" name="password" type="password" autoComplete="current-password" required maxLength={256} className={inputCls} />
        </Field>
        {needCode ? (
          <Field id="mfa_code" label="One-time or recovery code">
            <input id="mfa_code" name="mfa_code" type="text" inputMode="text" autoComplete="one-time-code" autoFocus required maxLength={32} className={inputCls} />
          </Field>
        ) : null}
        <button type="submit" disabled={busy} className={buttonCls}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      <p className="mt-6 text-sm text-muted">
        <Link href="/reset-password" className="text-accent underline-offset-4 hover:underline">Forgot password?</Link>
        <br />
        No account? <Link href="/register" className="text-accent underline-offset-4 hover:underline">Create a workspace</Link>
      </p>
    </AuthCard>
  );
}
