import { useEffect, useState } from "react";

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

/** The device clock: only for countdowns that are cosmetic and refetch at zero (the seller's extra-beat banner). */
export const deviceClock: Clock = { now: () => Date.now() };

/** Remaining time to a deadline, ticking every 250 ms; null deadline gives 0. */
export function useRemainingMs(deadlineAtIso: string | null, clock: Clock): number {
  const [ms, setMs] = useState(() => (deadlineAtIso ? remainingMs(deadlineAtIso, clock) : 0));
  useEffect(() => {
    const tick = () => setMs(deadlineAtIso ? remainingMs(deadlineAtIso, clock) : 0);
    tick();
    const id = setInterval(tick, 250);
    return () => clearInterval(id);
  }, [deadlineAtIso, clock]);
  return ms;
}
