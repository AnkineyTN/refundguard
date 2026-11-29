import { createRng } from "./rng";
import { seedState } from "./seed";
import type { Ctx, MockState } from "./state";

export const T0 = Date.parse("2026-11-29T08:00:00.000Z");
export const ORIGIN = "http://localhost";

/** Fresh seeded state plus a context whose clock tests move by hand. */
export function fixture(seed = "t") {
  const state: MockState = seedState(T0);
  const ctx: Ctx = { now: T0, rng: createRng(seed), origin: ORIGIN };
  return { state, ctx, tick: (ms: number) => void (ctx.now += ms) };
}
