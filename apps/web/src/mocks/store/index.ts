import { ASSISTANT_OUTCOMES, type AssistantOutcome } from "./assistant";
import { createRng, type Rng } from "./rng";
import { seedState } from "./seed";
import { SCENARIOS, type Ctx, type MockState, type Scenario } from "./state";
import { settle } from "./verdict";

/** Browser singleton of the mock backend, persisted in localStorage (key tk-mock-v4). */
const KEY = "tk-mock-v4";
let state: MockState | null = null;
const rng: Rng = createRng();
const listeners = new Set<() => void>();

function load(): MockState {
  try {
    const raw = globalThis.localStorage?.getItem(KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as MockState;
      if (parsed.version === 4) return parsed;
    }
  } catch {
    /* private mode or corrupt data: start fresh */
  }
  return seedState(Date.now());
}

export function getState(): MockState {
  state ??= load();
  return state;
}

export function save(): void {
  try {
    globalThis.localStorage?.setItem(KEY, JSON.stringify(getState()));
  } catch {
    /* quota or private mode: keep in memory */
  }
  for (const fn of listeners) fn();
}

export function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function ctxNow(origin = globalThis.location?.origin ?? "http://localhost"): Ctx {
  return { now: Date.now(), rng, origin };
}

/** Runs one mock "server" operation: settle pending verdicts, run, persist. */
export function transact<T>(fn: (s: MockState, ctx: Ctx) => T): T {
  const s = getState();
  const ctx = ctxNow();
  settle(s, ctx);
  try {
    return fn(s, ctx);
  } finally {
    save();
  }
}

export function resetStore(): void {
  state = seedState(Date.now());
  save();
}

export function updateSettings(patch: Partial<MockState["settings"]>): void {
  Object.assign(getState().settings, patch);
  save();
}

/** ?scenario=<key>, ?latency=fast|normal, ?email=sent|failed|not_sent, ?assistant=<outcome>, ?reset=1 on any URL. */
export function applyUrlFlags(search: string): void {
  const q = new URLSearchParams(search);
  if (q.get("reset") === "1") resetStore();
  const scenario = q.get("scenario");
  if (scenario && (SCENARIOS as readonly string[]).includes(scenario)) updateSettings({ scenario: scenario as Scenario });
  const latency = q.get("latency");
  if (latency === "fast" || latency === "normal") updateSettings({ latency });
  const email = q.get("email");
  if (email === "sent" || email === "failed" || email === "not_sent") updateSettings({ emailOutcome: email });
  const assistant = q.get("assistant");
  if (ASSISTANT_OUTCOMES.some(([key]) => key === assistant)) updateSettings({ assistantOutcome: assistant as AssistantOutcome });
}
