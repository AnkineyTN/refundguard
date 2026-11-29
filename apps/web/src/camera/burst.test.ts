import { describe, expect, it } from "vitest";
import { captureBurst } from "./burst";

describe("captureBurst", () => {
  it("grabs 3 frames spaced by the gap and stamps each", async () => {
    const waits: number[] = [];
    let n = 0;
    const out = await captureBurst({
      count: 3,
      gapMs: 400,
      grab: async () => new Blob([String(n++)]),
      now: () => new Date(Date.UTC(2026, 10, 29, 8, 0, 0, n * 400)),
      wait: async (ms) => void waits.push(ms),
    });
    expect(out.frames).toHaveLength(3);
    expect(out.times).toEqual(["2026-11-29T08:00:00.000Z", "2026-11-29T08:00:00.400Z", "2026-11-29T08:00:00.800Z"]);
    expect(waits).toEqual([400, 400]);
  });

  it("propagates a grab failure", async () => {
    await expect(
      captureBurst({ count: 3, gapMs: 0, grab: async () => Promise.reject(new Error("no frame")), now: () => new Date(), wait: async () => undefined }),
    ).rejects.toThrow("no frame");
  });
});
