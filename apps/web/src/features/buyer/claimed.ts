/**
 * Router state handed from the request form to /capture and /done: the labels of the lines the buyer just sent.
 * No personal data, never in the URL. Lost on reload, so every reader treats it as optional.
 */
export interface ClaimedState {
  claimed: string[];
}

export function claimedFrom(state: unknown): string[] {
  const c = (state as Partial<ClaimedState> | null)?.claimed;
  return Array.isArray(c) ? c.filter((x): x is string => typeof x === "string") : [];
}
