"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AuthError, describeAuthError, forgotPassword, resetPassword } from "@/lib/auth/client";
import { AuthCard, buttonCls, Field, FormError, inputCls } from "./AuthCard";

export function ResetPasswordForm() {
  const token = useSearchParams().get("token");
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<"reset" | "requested" | null>(null);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    setFields({});
    try {
      if (token) {
        const pw = String(f.get("password") ?? "");
        if (pw !== String(f.get("confirm") ?? "")) {
          setFields({ confirm: "Passwords do not match." });
          return;
        }
        setBusy(true);
        await resetPassword(token, pw);
        setDone("reset");
      } else {
        setBusy(true);
        await forgotPassword(String(f.get("email") ?? "").trim());
        setDone("requested");
      }
    } catch (err) {
      if (err instanceof AuthError) setFields(err.fieldErrors);
      setError(describeAuthError(err));
    } finally {
      setBusy(false);
    }
  }

  const back = <Link href="/login" className="text-accent underline-offset-4 hover:underline">Back to sign in</Link>;
  if (done) {
    return (
      <AuthCard title="Reset password" subtitle={done === "reset" ? "Your password was changed." : "Request received."}>
        <p role="status" className="text-sm text-muted">
          {done === "reset"
            ? "Sign in with your new password. Other sessions were signed out."
            : "If that account exists, a reset link was placed in its notification inbox. This deployment has no email transport."}
        </p>
        <p className="mt-6 text-sm">{back}</p>
      </AuthCard>
    );
  }
  return (
    <AuthCard title="Reset password" subtitle={token ? "Choose a new password (min 10 characters)." : "Request a reset link for your account."}>
      <form onSubmit={onSubmit} className="space-y-4">
        <FormError message={error} />
        {token ? (
          <>
            <Field id="password" label="New password" error={fields.new_password}>
              <input id="password" name="password" type="password" autoComplete="new-password" required minLength={10} maxLength={256} className={inputCls} />
            </Field>
            <Field id="confirm" label="Confirm password" error={fields.confirm}>
              <input id="confirm" name="confirm" type="password" autoComplete="new-password" required className={inputCls} />
            </Field>
          </>
        ) : (
          <Field id="email" label="Email">
            <input id="email" name="email" type="email" autoComplete="username" required className={inputCls} />
          </Field>
        )}
        <button type="submit" disabled={busy} className={buttonCls}>{busy ? "Working…" : token ? "Change password" : "Request reset"}</button>
      </form>
      <p className="mt-6 text-sm">{back}</p>
    </AuthCard>
  );
}
