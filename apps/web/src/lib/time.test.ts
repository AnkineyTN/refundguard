import { afterEach, describe, expect, it, vi } from "vitest";
import { createServerClock, formatMmSs, remainingMs } from "./time";

afterEach(() => vi.useRealTimers());

describe("server clock", () => {
  it("remainingMs ignores device clock offset (Review Focus 3)", () => {
    let perf = 1000;
    const clock = createServerClock("2026-11-29T08:00:00.000Z", 1000, () => perf);
    vi.useFakeTimers();
    vi.setSystemTime(Date.parse("2026-11-29T08:05:00.000Z")); // device clock 5 min ahead
    expect(remainingMs("2026-11-29T08:01:00.000Z", clock)).toBe(60_000);
    perf += 15_000;
    expect(remainingMs("2026-11-29T08:01:00.000Z", clock)).toBe(45_000);
  });

  it("countdown clamps at 0 and formats mm:ss", () => {
    let perf = 0;
    const clock = createServerClock("2026-11-29T08:00:00.000Z", 0, () => perf);
    perf = 90_000;
    expect(remainingMs("2026-11-29T08:01:00.000Z", clock)).toBe(0);
    expect(formatMmSs(0)).toBe("00:00");
    expect(formatMmSs(59_001)).toBe("01:00");
    expect(formatMmSs(5_000)).toBe("00:05");
  });
});
