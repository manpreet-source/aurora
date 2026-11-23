import type { Metadata } from "next";
import { BackupsView } from "./BackupsView";

export const metadata: Metadata = { title: "Backups" };
export default function Page() {
  return <BackupsView />;
}
