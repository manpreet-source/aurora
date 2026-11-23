"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { describeAuthError, logout } from "@/lib/auth/client";

/** Drop-in logout control for the shell/topbar. Revokes the server session, then returns to /login. */
export function LogoutButton({ className }: { className?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onClick() {
    setBusy(true);
    setError(null);
    try {
      await logout();
      router.replace("/login?reason=signed_out");
      router.refresh();
    } catch (e) {
      setError(describeAuthError(e));
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" onClick={onClick} disabled={busy} className={className}>{busy ? "Signing out…" : "Sign out"}</button>
      {error ? <span role="alert" className="text-xs text-warm">{error}</span> : null}
    </>
  );
}
