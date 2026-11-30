import { contractErrors } from "@/lib/contracts";

/** DEV only: warns when an API response breaks its contract def. Never throws. */
export function devValidate(def: string, data: unknown, where: string): void {
  if (!import.meta.env.DEV) return;
  const errors = contractErrors(def, data);
  if (errors.length) console.warn("[contract]", where, def, errors);
}
