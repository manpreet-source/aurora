import type { Metadata } from "next";
import { SimulatorApp } from "@/features/simulator/SimulatorApp";

export const metadata: Metadata = { title: "Simulator" };

export default function Page() {
  return <SimulatorApp />;
}
