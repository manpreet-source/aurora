import type { Metadata } from "next";
import { InnovationView } from "@/features/innovation/InnovationView";

export const metadata: Metadata = { title: "Innovation" };

export default function Page() {
  return <InnovationView />;
}
