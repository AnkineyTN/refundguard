/** Mock/real switch per API group (Revision 2 §3). The `buyer` group always moves as a unit. */
export const API_GROUPS = ["public", "buyer", "seller"] as const;
export type ApiGroup = (typeof API_GROUPS)[number];

export function parseRealGroups(raw: string | undefined): Set<ApiGroup> {
  const out = new Set<ApiGroup>();
  for (const part of (raw ?? "").split(",")) {
    const g = part.trim();
    if ((API_GROUPS as readonly string[]).includes(g)) out.add(g as ApiGroup);
  }
  return out;
}

export function realGroups(): Set<ApiGroup> {
  return parseRealGroups(import.meta.env.VITE_API_REAL);
}

export function mockedGroups(real: Set<ApiGroup> = realGroups()): ApiGroup[] {
  return API_GROUPS.filter((g) => !real.has(g));
}

export function groupOf(path: string): ApiGroup {
  if (path.startsWith("/api/buyer")) return "buyer";
  if (path.startsWith("/api/seller")) return "seller";
  return "public";
}
