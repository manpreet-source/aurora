"use client";
import { useState } from "react";
import { ErrorState } from "@/components/ui/EmptyState";
import { LoadingState } from "@/components/ui/Skeleton";
import { Tabs } from "@/components/ui/Tabs";
import { api } from "@/lib/api/endpoints";
import { useApiQuery } from "@/lib/api/hooks/use-polling";
import { AccessPanel } from "./AccessPanel";
import { AccountPanel } from "./AccountPanel";
import { BudgetsPanel } from "./BudgetsPanel";
import { BackupsPanel } from "./BackupsPanel";
import { ComputePanel } from "./ComputePanel";
import { GeneralPanel } from "./GeneralPanel";
import { IntegrationsPanel } from "./IntegrationsPanel";
import { NotificationsPanel } from "./NotificationsPanel";
import { SignInPanel } from "./SignInPanel";
import { errMessage, errRequestId } from "./shared";

export function SettingsView() {
  const [tab, setTab] = useState("general");
  const me = useApiQuery((s) => api.auth.me(s), []);
  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 px-4 py-6 sm:px-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="mt-1 text-sm text-muted">Workspace defaults, compute, budgets, integrations, access, sign-in security, notifications and backups. Every value here is read from and saved to the server.</p>
      </header>
      {me.data ? (
        <Tabs
          label="Settings sections"
          value={tab}
          onChange={setTab}
          items={[
            { id: "general", label: "General", content: <GeneralPanel perms={me.data.permissions} /> },
            { id: "compute", label: "Compute", content: <ComputePanel perms={me.data.permissions} /> },
            { id: "budgets", label: "Budgets", content: <BudgetsPanel perms={me.data.permissions} /> },
            { id: "integrations", label: "Integrations", content: <IntegrationsPanel perms={me.data.permissions} /> },
            { id: "access", label: "Users & roles", content: <AccessPanel perms={me.data.permissions} /> },
            { id: "signin", label: "Sign-in security", content: <SignInPanel me={me.data} /> },
            { id: "notifications", label: "Notifications", content: <NotificationsPanel perms={me.data.permissions} /> },
            { id: "backups", label: "Backups", content: <BackupsPanel perms={me.data.permissions} /> },
            { id: "account", label: "Account", content: <AccountPanel me={me.data} /> },
          ]}
        />
      ) : me.error ? (
        <ErrorState title="Could not load your session" message={errMessage(me.error)} requestId={errRequestId(me.error)} onRetry={() => void me.refetch()} />
      ) : (
        <LoadingState label="Loading settings" />
      )}
    </div>
  );
}
