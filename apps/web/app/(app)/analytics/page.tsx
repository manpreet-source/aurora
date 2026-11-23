import type { Metadata } from "next";
import { AnalyticsView } from "@/features/analytics/AnalyticsView";

export const metadata: Metadata = { title: "Analytics · Aurora" };

export default function AnalyticsPage() {
  return <AnalyticsView />;
}
