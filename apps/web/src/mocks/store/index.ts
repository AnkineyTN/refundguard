import { clear as idbClear, createStore } from "idb-keyval";
import type { Ctx } from "./buyer";
import { createRng } from "./rng";
import { seed } from "./seed";
import { DEFAULT_SETTINGS, SCENARIOS, type MockState, type Scenario, type Settings } from "./state";

const KEY = "rg.mockState";
export const blobStore = typeof indexedDB === "undefined" ? undefined : createStore("rg-mock", "blobs");

let state: MockState | null = null;
const listeners = new Set<() => void>();

function load(): MockState {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as MockState;
      if (parsed.version === 3) return parsed;
    }
  } catch {
    /* corrupted or unavailable storage → fresh seed */
  }
  return seed();
}

function save(s: MockState): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* quota or private mode: keep in memory */
  }
  listeners.forEach((l) => l());
}

export function getState(): MockState {
  return (state ??= load());
}

export function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function mockNow(s: MockState = getState()): number {
  return Date.now() + s.settings.clockOffsetMs;
}

export function makeCtx(s: MockState = getState()): Ctx {
  return { now: mockNow(s), rng: createRng(), origin: globalThis.location?.origin ?? "http://localhost" };
}

/**
 * Runs a rule on a copy of the state and commits the copy — also when the rule throws a MockError,
 * because some errors (late frame, completed challenge) carry state changes the server would persist.
 */
export function run<T>(fn: (s: MockState, ctx: Ctx) => T): T {
  const draft = structuredClone(getState());
  const ctx = makeCtx(draft);
  try {
    return fn(draft, ctx);
  } finally {
    state = draft;
    save(draft);
  }
}

export function updateSettings(patch: Partial<Settings>): void {
  run((s) => Object.assign(s.settings, patch));
}

export async function reset(): Promise<void> {
  const keep = getState().settings;
  state = seed({ ...DEFAULT_SETTINGS, scenario: keep.scenario, checkLatencyMs: keep.checkLatencyMs, verdictLatencyMs: keep.verdictLatencyMs });
  save(state);
  if (blobStore) await idbClear(blobStore);
}

/** `?scenario=`, `?latency=fast`, `?reset=1` on any URL. */
export async function applyUrlFlags(search: string): Promise<void> {
  const q = new URLSearchParams(search);
  if (q.get("reset") === "1") await reset();
  const scenario = q.get("scenario");
  if (scenario && (SCENARIOS as readonly string[]).includes(scenario)) updateSettings({ scenario: scenario as Scenario });
  if (q.get("latency") === "fast") updateSettings({ checkLatencyMs: [300, 500], verdictLatencyMs: [2000, 3000] });
}

/** Test helper. */
export function __setState(s: MockState | null): void {
  state = s;
}
