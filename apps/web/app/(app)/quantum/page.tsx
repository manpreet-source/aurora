import type { Metadata } from "next";
import { QuantumView } from "@/features/quantum/QuantumView";

export const metadata: Metadata = { title: "Quantum Laboratory" };

export default function Page() {
  return <QuantumView />;
}
