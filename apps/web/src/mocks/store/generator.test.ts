import type { RefundReason } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { generateChallenge, REASON_POOLS, stepVariant } from "./generator";
import { createRng } from "./rng";

const reasons = Object.keys(REASON_POOLS) as RefundReason[];

describe("generateChallenge (docs/05 §2)", () => {
  it.each(reasons)("%s: step 0 is code_with_product and steps 1-3 permute the pool", (reason) => {
    const c = generateChallenge(reason, createRng(reason));
    expect(c.steps[0]!.kind).toBe("code_with_product");
    expect(c.steps.slice(1).map((s) => s.kind).sort()).toEqual([...REASON_POOLS[reason]].sort());
  });

  it("code alphabet, unique fingers, time limits, schema-valid", () => {
    for (let i = 0; i < 200; i++) {
      const c = generateChallenge(reasons[i % 4]!, createRng(`s${i}`));
      expect(c.steps[0]!.params.code).toMatch(/^[ACDEFHJKMNPRTUVWXY34679]{4}$/);
      const fingers = c.steps.map((s) => s.params.fingers).filter((f) => f !== undefined);
      expect(new Set(fingers).size).toBe(fingers.length);
      for (const s of c.steps) {
        expect(s.time_limit_s).toBe(s.kind === "code_with_product" ? 60 : s.kind === "box_contents" ? 30 : 20);
      }
      expect(contractErrors("challenge", c)).toEqual([]);
    }
  });

  it("variant changes code/fingers/side and keeps kind", () => {
    const rng = createRng("v");
    const c = generateChallenge("damaged", rng);
    for (const s of c.steps) {
      const v = stepVariant(s, rng);
      expect(v.kind).toBe(s.kind);
      if (s.params.code) expect(v.params.code).not.toBe(s.params.code);
      if (s.params.fingers) expect(v.params.fingers).not.toBe(s.params.fingers);
      if (s.params.side) expect(v.params.side).not.toBe(s.params.side);
    }
  });
});
