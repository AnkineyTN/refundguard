import type { MockState, RequestRec } from "./state";
import type { Rng } from "./rng";

/** Placeholder until Slice 3 adds fixtures: moves the request out of `analyzing`. */
export function materializeVerdict(s: MockState, r: RequestRec, _rng: Rng): void {
  r.status = s.settings.scenario === "analysis_failed" ? "analysis_failed" : "awaiting_review";
  r.verdictReadyAt = null;
}
