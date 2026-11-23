import type { Metadata } from "next";
import { SelfImprovementView } from "@/features/self-improvement/SelfImprovementView";

export const metadata: Metadata = { title: "Self-improvement" };

export default function Page() {
  return <SelfImprovementView />;
}
