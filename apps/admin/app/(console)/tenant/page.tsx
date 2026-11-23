import type { Metadata } from "next";
import { TenantView } from "./TenantView";

export const metadata: Metadata = { title: "Tenant" };
export default function Page() {
  return <TenantView />;
}
