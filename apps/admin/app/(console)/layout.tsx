import type { ReactNode } from "react";
import { ConsoleGate } from "@/components/Shell";

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  return <ConsoleGate>{children}</ConsoleGate>;
}
