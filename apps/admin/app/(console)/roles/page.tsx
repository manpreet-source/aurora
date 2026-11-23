import type { Metadata } from "next";
import { RolesView } from "./RolesView";

export const metadata: Metadata = { title: "Roles and permissions" };
export default function Page() {
  return <RolesView />;
}
