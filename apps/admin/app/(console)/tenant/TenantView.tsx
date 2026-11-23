"use client";

import { useSession } from "@/components/session";
import { Card, Empty, fmtDate, PageHeader } from "@/components/ui";

export function TenantView() {
  const me = useSession();
  const t = me.tenant;
  return (
    <>
      <PageHeader title="Tenant" intro="The workspace your session is bound to. Every request is scoped to exactly one tenant taken from your session; the console never sends a tenant id." />
      <div className="space-y-6">
        <Card title="Current tenant">
          <dl className="grid gap-4 text-sm sm:grid-cols-3">
            <div><dt className="text-muted">Name</dt><dd className="font-medium">{t.name}</dd></div>
            <div><dt className="text-muted">Slug</dt><dd className="font-mono">{t.slug}</dd></div>
            <div><dt className="text-muted">Tenant id</dt><dd className="break-all font-mono text-xs">{t.id}</dd></div>
          </dl>
        </Card>
        <Card title="Your access in this tenant">
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div><dt className="text-muted">Signed in as</dt><dd>{me.user.display_name} ({me.user.email})</dd></div>
            <div><dt className="text-muted">Roles</dt><dd>{me.user.roles.join(", ") || "none"}</dd></div>
            <div><dt className="text-muted">Session expires</dt><dd>{fmtDate(me.expires_at)}</dd></div>
            <div><dt className="text-muted">Effective permissions</dt><dd>{me.permissions.length}</dd></div>
          </dl>
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-muted">Show permissions</summary>
            <ul className="mt-2 flex flex-wrap gap-1">{me.permissions.map((p) => <li key={p}><code className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-xs">{p}</code></li>)}</ul>
          </details>
        </Card>
        <Empty title="Other tenants are not listed here">
          The API exposes no cross-tenant listing or management endpoint, so this console manages only the tenant of the signed-in session. New tenants are created through workspace registration.
        </Empty>
      </div>
    </>
  );
}
