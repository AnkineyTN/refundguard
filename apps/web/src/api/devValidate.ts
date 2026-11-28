import { contractErrors, type ContractDef } from "@/lib/contracts";

/** DEV only: logs when a contract-owned object (Verdict, CaptureMeta, step params) breaks its schema. */
export function devValidate(def: ContractDef, data: unknown, where: string): void {
  if (!import.meta.env.DEV || data == null) return;
  const errors = contractErrors(def, data);
  if (errors.length) console.error(`[contract] ${where}: ${def} invalid`, errors, data);
}
