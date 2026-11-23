import type { Metadata } from "next";
import { SettingsView } from "./SettingsView";

export const metadata: Metadata = { title: "System settings" };
export default function Page() {
  return <SettingsView />;
}
