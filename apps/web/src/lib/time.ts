/**
 * Server-anchored clock: serverNow + elapsed monotonic time since it was received.
 * Never compares the device's Date.now() with server timestamps (Review Focus 3).
 */
export interface Clock {
  now(): number;
}

export function createServerClock(serverNowIso: string, receivedAtPerf: number = performance.now(), perf: () => number = () => performance.now()): Clock {
  const base = Date.parse(serverNowIso);
  return { now: () => base + (perf() - receivedAtPerf) };
}

export function remainingMs(deadlineAtIso: string, clock: Clock): number {
  return Math.max(0, Date.parse(deadlineAtIso) - clock.now());
}

export function formatMmSs(ms: number): string {
  const total = Math.ceil(ms / 1000);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}
