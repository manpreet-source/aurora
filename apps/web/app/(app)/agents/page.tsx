import type { Metadata } from "next";
import { AgentsView } from "@/features/agents/AgentsView";

export const metadata: Metadata = { title: "Agents" };

export default function Page() {
  return <AgentsView />;
}
