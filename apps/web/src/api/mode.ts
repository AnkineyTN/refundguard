import { ENDPOINTS, type ApiGroup } from "./endpoints";

export type { ApiGroup } from "./endpoints";

/** Groups that can be mocked; `system` (health) always goes to the real API. */
export const MOCKABLE_GROUPS = ["seller", "buyer"] as const satisfies readonly ApiGroup[];
export type MockableGroup = (typeof MOCKABLE_GROUPS)[number];

/** VITE_API_REAL is a comma list, e.g. "buyer" or "buyer,seller". Unknown names are ignored. */
export function parseRealGroups(raw: string | undefined): Set<MockableGroup> {
  const out = new Set<MockableGroup>();
  for (const part of (raw ?? "").split(",")) {
    const g = part.trim();
    if ((MOCKABLE_GROUPS as readonly string[]).includes(g)) out.add(g as MockableGroup);
  }
  return out;
}

export function realGroups(): Set<MockableGroup> {
  return parseRealGroups(import.meta.env.VITE_API_REAL);
}

export function mockedGroups(real: Set<MockableGroup> = realGroups()): MockableGroup[] {
  return MOCKABLE_GROUPS.filter((g) => !real.has(g));
}

export function groupOfEndpoint(id: keyof typeof ENDPOINTS): ApiGroup {
  return ENDPOINTS[id].group;
}
