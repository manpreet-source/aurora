"use client";
import { useEffect, useState } from "react";
import { Tabs } from "@/components/ui";
import { ApprovalsTab } from "./ApprovalsTab";
import { InboxTab } from "./InboxTab";
import { PreferencesTab } from "./PreferencesTab";
import { badgeText } from "./logic";
import { useUnreadCount } from "./useUnreadCount";

const TABS = ["inbox", "approvals", "preferences"] as const;

// ToastProvider is supplied by AppShell.
export function NotificationsView() {
  const [tab, setTab] = useState<string>("inbox");
  const unread = useUnreadCount();
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    if (t && (TABS as readonly string[]).includes(t)) setTab(t);
  }, []);
  const count = badgeText(unread.count);
  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <header>
        <h1 className="text-xl font-semibold">Notifications</h1>
        <p className="mt-1 text-sm text-muted">
          {unread.count === null
            ? unread.error ? "Unread count unavailable." : "Checking unread count…"
            : unread.count === 0 ? "You are all caught up." : `${unread.count} unread.`}
        </p>
      </header>
      <Tabs
        label="Notification sections"
        value={tab}
        onChange={setTab}
        items={[
          { id: "inbox", label: count ? `Inbox (${count})` : "Inbox", content: <InboxTab onChanged={() => void unread.refetch()} /> },
          { id: "approvals", label: "Approvals", content: <ApprovalsTab onChanged={() => void unread.refetch()} /> },
          { id: "preferences", label: "Preferences", content: <PreferencesTab /> },
        ]}
      />
    </div>
  );
}
