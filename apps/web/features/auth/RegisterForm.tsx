"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AuthError, describeAuthError, register } from "@/lib/auth/client";
import { DEFAULT_HOME } from "@/lib/auth/guard";
import { AuthCard, buttonCls, Field, FormError, inputCls } from "./AuthCard";

export function RegisterForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const password = String(f.get("password") ?? "");
    if (password !== String(f.get("confirm") ?? "")) {
      setFields({ confirm: "Passwords do not match." });
      return;
    }
    setBusy(true);
    setError(null);
    setFields({});
    try {
      await register({
        email: String(f.get("email") ?? "").trim(),
        password,
        display_name: String(f.get("display_name") ?? "").trim(),
        tenant_name: String(f.get("tenant_name") ?? "").trim(),
      });
      router.replace(DEFAULT_HOME);
      router.refresh();
    } catch (err) {
      if (err instanceof AuthError) setFields(err.fieldErrors);
      setError(
        err instanceof AuthError && (err.status === 403 || err.status === 404)
          ? `Registration is not available on this deployment. Ask an administrator for an account. (${err.code})`
          : describeAuthError(err),
      );
      setBusy(false);
    }
  }

  const bad = (k: string) => (fields[k] ? true : undefined);
  return (
    <AuthCard title="Create workspace" subtitle="You become the owner of a new, isolated tenant.">
      <form onSubmit={onSubmit} className="space-y-4">
        <FormError message={error} />
        <Field id="tenant_name" label="Workspace name" error={fields.tenant_name}>
          <input id="tenant_name" name="tenant_name" required minLength={2} maxLength={120} aria-invalid={bad("tenant_name")} className={inputCls} />
        </Field>
        <Field id="display_name" label="Your name" error={fields.display_name}>
          <input id="display_name" name="display_name" autoComplete="name" required maxLength={120} aria-invalid={bad("display_name")} className={inputCls} />
        </Field>
        <Field id="email" label="Email" error={fields.email}>
          <input id="email" name="email" type="email" autoComplete="username" required aria-invalid={bad("email")} className={inputCls} />
        </Field>
        <Field id="password" label="Password (min. 10 characters)" error={fields.password}>
          <input id="password" name="password" type="password" autoComplete="new-password" required minLength={10} maxLength={256} aria-invalid={bad("password")} className={inputCls} />
        </Field>
        <Field id="confirm" label="Confirm password" error={fields.confirm}>
          <input id="confirm" name="confirm" type="password" autoComplete="new-password" required minLength={10} maxLength={256} aria-invalid={bad("confirm")} className={inputCls} />
        </Field>
        <button type="submit" disabled={busy} className={buttonCls}>{busy ? "Creating…" : "Create workspace"}</button>
      </form>
      <p className="mt-6 text-sm text-muted">
        Already have an account? <Link href="/login" className="text-accent underline underline-offset-4 hover:no-underline">Sign in</Link>
      </p>
    </AuthCard>
  );
}
