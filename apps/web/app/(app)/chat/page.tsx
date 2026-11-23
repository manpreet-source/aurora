import { Suspense } from "react";
import type { Metadata } from "next";
import { ChatView } from "@/features/chat/ChatView";

export const metadata: Metadata = { title: "Chat" };

export default function ChatPage() {
  return (
    <Suspense fallback={<p role="status" className="p-6 text-sm text-muted">Loading chat…</p>}>
      <ChatView />
    </Suspense>
  );
}
