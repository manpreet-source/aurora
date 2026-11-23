"use client";

import { createContext, useContext } from "react";
import { can, type MeOut } from "@aurora/api";

const Ctx = createContext<MeOut | null>(null);
export const SessionProvider = Ctx.Provider;

export function useSession(): MeOut {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside console layout");
  return v;
}
export function useCan(permission: string): boolean {
  return can(useSession().permissions, permission);
}
