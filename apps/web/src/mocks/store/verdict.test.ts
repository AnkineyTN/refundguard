import type { CaptureMeta, Verdict } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createRequest, nextStep, startChallenge, submitFrame, type Ctx } from "./buyer";
import { createRng } from "./rng";
import { seed, seedEmpty } from "./seed";
import type { MockState, Scenario } from "./state";
import { buildVerdict, chooseFixture, VERDICT_FIXTURES } from "./verdict";

const RANK = { reject: 0, review: 1, accept: 2 } as const;

/** docs/05 §4.2–4.3, used only to check that fixtures are internally consistent. */
function expected(v: Verdict) {
  const act = v.signals.filter((s) => s.status !== "skipped");
  const score = Math.round((100 * act.reduce((a, s) => a + s.weight * s.value, 0)) / act.reduce((a, s) => a + s.weight, 0));
  let label: Verdict["label"] = score >= 80 ? "accept" : score >= 50 ? "review" : "reject";
  for (const h of v.hard_rules) {
    const cap = h.code === "duplicate_across_requests" || h.code === "reused_reference_image" ? "reject" : "review";
    if (RANK[cap] < RANK[label]) label = cap;
  }
  const weakest = [...act].sort((a, b) => a.value - b.value || b.weight - a.weight)[0]!.key;
  return { score, label, weakest };
}

describe("verdict fixtures", () => {
  it.each(Object.entries(VERDICT_FIXTURES))("%s validates and is internally consistent", (_name, v) => {
    expect(contractErrors("verdict", v)).toEqual([]);
    const e = expected(v);
    expect([v.score, v.label, v.weakest_signal, v.suggested_focus]).toEqual([e.score, e.label, e.weakest, e.weakest]);
    for (const s of v.signals) {
      if (s.status === "skipped") continue;
      expect(s.status).toBe(s.value >= 0.8 ? "ok" : s.value >= 0.5 ? "weak" : "fail");
    }
    expect(v.low_confidence).toBe(v.signals.some((s) => s.status === "skipped"));
  });

  it("code_step_failed verdict label is never accept (docs/01 §7)", () => {
    expect(VERDICT_FIXTURES["review-code-step-failed"].label).not.toBe("accept");
  });
});

describe("buildVerdict", () => {
  const meta: CaptureMeta = { captured_at_client: "2026-11-29T08:00:05.000Z", step_shown_at_client: "2026-11-29T08:00:00.000Z", hidden_count: 0 };
  function completed(scenario: Scenario, productId = "prod_mug") {
    const s: MockState = seedEmpty();
    s.settings.scenario = scenario;
    const ctx: Ctx = { now: Date.parse("2026-11-29T08:00:00Z"), rng: createRng("b"), origin: "https://x" };
    const { requestCode } = createRequest(s, { shopSlug: "demo-shop", orderCode: "ORD-1", email: "a@b.cd", productId, reason: "damaged", description: "" }, ctx);
    const { challengeId } = startChallenge(s, requestCode, ctx);
    for (let i = 0; i < 8 && s.challenges[0]!.status === "active"; i++) {
      const st = nextStep(s, challengeId, ctx);
      submitFrame(s, st.stepId, { imageType: "image/jpeg", imageSize: 10, metaRaw: JSON.stringify(meta) }, ctx);
    }
    return { s, r: s.requests[0]! };
  }

  it("buildVerdict patches only request_id and frame_refs", () => {
    const { s, r } = completed("all_pass");
    const v = buildVerdict(s, r, "accept");
    const f = VERDICT_FIXTURES.accept;
    expect(v.request_id).toBe(r.id);
    expect({ ...v, request_id: f.request_id, signals: v.signals.map((x) => ({ ...x, frame_refs: [] })) }).toEqual({
      ...f,
      signals: f.signals.map((x) => ({ ...x, frame_refs: [] })),
    });
    const frameIds = new Set(s.frames.map((x) => x.id));
    const refs = v.signals.flatMap((x) => x.frame_refs);
    expect(refs.length).toBeGreaterThan(0);
    for (const ref of refs) expect(frameIds.has(ref)).toBe(true);
    expect(contractErrors("verdict", v)).toEqual([]);
  });

  it("chooses the fixture by scenario and state", () => {
    expect(chooseFixture(...args(completed("all_pass")), "all_pass")).toBe("accept");
    expect(chooseFixture(...args(completed("wrong_code_twice")), "wrong_code_twice")).toBe("review-code-step-failed");
    expect(chooseFixture(...args(completed("duplicate")), "duplicate")).toBe("reject-duplicate");
    expect(chooseFixture(...args(completed("all_pass", "prod_noref")), "all_pass")).toBe("low-confidence");
  });

  it("seed has three awaiting_review MUG-01 requests with verdicts and one new batch alert", () => {
    const s = seed();
    expect(s.requests.filter((r) => r.status === "awaiting_review")).toHaveLength(3);
    expect(s.verdicts).toHaveLength(3);
    expect(s.batchAlerts).toMatchObject([{ status: "new", defectType: "crack_broken" }]);
  });
});

function args({ s, r }: { s: MockState; r: MockState["requests"][number] }): [MockState, MockState["requests"][number]] {
  return [s, r];
}
