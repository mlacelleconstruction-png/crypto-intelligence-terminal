"use client";
import { createContext, type ReactNode } from "react";
import type { Json } from "./api";

/** Snapshot build only: API responses exported at build time, keyed by API path. useApi/useEvents start
 *  from these, so the pre-rendered HTML already shows the snapshot's real values (readers without
 *  JavaScript see them too). Empty everywhere else, so the local dashboard behaves exactly as before. */
export const SeedContext = createContext<Record<string, Json>>({});

export function SeedProvider({ seed, children }: { seed: Record<string, Json>; children: ReactNode }) {
  return <SeedContext.Provider value={seed}>{children}</SeedContext.Provider>;
}
