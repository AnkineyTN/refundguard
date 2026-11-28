import type { CaptureMeta } from "@refundguard/contracts/types";
import { beforeEach, describe, expect, it } from "vitest";
import {
  buyerStatusOf,
  buyerView,
  createRequest,
  exchangeToken,
  nextStep,
  rotateTrackingLink,
  startChallenge,
  submitFrame,
  type Ctx,
} from "./buyer";
import { createRng } from "./rng";
import { seedEmpty as seed } from "./seed";
import { MockError, type MockState, type Scenario } from "./state";

const T0 = Date.parse("2026-11-29T08:00:00.000Z");
let s: MockState;
let clock: number;
const ctx = (): Ctx => ({ now: clock, rng: createRng(`r${clock}`), origin: "https://x.test" });
const meta: CaptureMeta = {
  captured_at_client: "2026-11-29T08:00:05.000Z",
  step_shown_at_client: "2026-11-29T08:00:00.000Z",
  hidden_count: 0,
  camera_label: "",
  facing_mode: "environment",
  track_width: 1920,
  track_height: 1080,
  device_is_mobile: true,
  camera_restarted: false,
  user_agent: "test",
};
const jpeg = { imageType: "image/jpeg", imageSize: 100_000, metaRaw: JSON.stringify(meta) };
const body = {
  shopSlug: "demo-shop",
  orderCode: " demo-001 ",
  email: "A@Gmail.com",
  productId: "prod_mug",
  reason: "damaged" as const,
  description: "Nứt quai.",
};

function err(fn: () => unknown): MockError {
  try {
    fn();
  } catch (e) {
    if (e instanceof MockError) return e;
    throw e;
  }
  throw new Error("expected MockError");
}

function setup(scenario: Scenario = "all_pass") {
  s = seed();
  s.settings.scenario = scenario;
  clock = T0;
  const { requestCode } = createRequest(s, body, ctx());
  const { challengeId } = startChallenge(s, requestCode, ctx());
  return { requestCode, challengeId };
}

beforeEach(() => {
  clock = T0;
});

describe("requests", () => {
  it("createRequest normalizes order code and email", () => {
    setup();
    expect(s.requests[0]).toMatchObject({ orderCode: "DEMO-001", email: "a@gmail.com" });
    expect(s.requests[0]!.code).toMatch(/^HS-[A-HJ-NP-Z2-9]{6}$/);
  });

  it("REQUEST_ALREADY_OPEN returns open code (BR-06, E-09)", () => {
    const { requestCode } = setup();
    const e = err(() => createRequest(s, { ...body, orderCode: "DEMO-001" }, ctx()));
    expect(e).toMatchObject({ status: 409, code: "REQUEST_ALREADY_OPEN", details: { requestCode } });
  });

  it("6th request per email per hour is RATE_LIMITED with retryAfterS", () => {
    s = seed();
    for (let i = 0; i < 5; i++) createRequest(s, { ...body, orderCode: `ORD-${i}` }, ctx());
    clock += 60_000;
    const e = err(() => createRequest(s, { ...body, orderCode: "ORD-9" }, ctx()));
    expect(e).toMatchObject({ status: 429, code: "RATE_LIMITED", details: { retryAfterS: 3540 } });
  });

  it("tracking link exchange and rotation", () => {
    s = seed();
    const res = createRequest(s, body, ctx());
    const token = new URL(res.trackingUrl).searchParams.get("t")!;
    s.session.buyerRequestIds = [];
    expect(err(() => buyerView(s, res.requestCode, ctx())).code).toBe("UNAUTHENTICATED");
    exchangeToken(s, { requestCode: res.requestCode, token });
    const rotated = rotateTrackingLink(s, res.requestCode, ctx());
    expect(rotated.trackingUrl).not.toBe(res.trackingUrl);
    expect(err(() => exchangeToken(s, { requestCode: res.requestCode, token })).code).toBe("FORBIDDEN");
  });

  it("buyerStatus mapping (G12)", () => {
    expect(buyerStatusOf("capturing")).toBe("in_progress");
    expect(buyerStatusOf("analysis_failed")).toBe("under_review");
    expect(buyerStatusOf("reshoot_requested")).toBe("reshoot_requested");
  });
});

describe("steps", () => {
  it("nextStep twice returns same stepId and attempts unchanged (E-04)", () => {
    const { challengeId } = setup();
    const a = nextStep(s, challengeId, ctx());
    clock += 10_000;
    const b = nextStep(s, challengeId, ctx());
    expect(b.stepId).toBe(a.stepId);
    expect(b.attemptNo).toBe(1);
    expect(b.serverNow).toBe(new Date(clock).toISOString());
    expect(b.params).toEqual(a.params);
  });

  it("frame at deadline+3000ms accepted, at +3001ms late 422 (BR-07)", () => {
    const { challengeId } = setup();
    const st = nextStep(s, challengeId, ctx());
    clock = Date.parse(st.deadlineAt) + 3000;
    expect(submitFrame(s, st.stepId, jpeg, ctx()).result.outcome).toBe("pass");

    const st1 = nextStep(s, challengeId, ctx());
    clock = Date.parse(st1.deadlineAt) + 3001;
    const e = err(() => submitFrame(s, st1.stepId, jpeg, ctx()));
    expect(e).toMatchObject({ status: 422, code: "STEP_DEADLINE_EXCEEDED", details: { outcome: "late", next: "retry" } });
  });

  it("attempt 2 has new params; second non-pass fails step and next is next_step (BR-08, E-02)", () => {
    const { challengeId } = setup("wrong_code_twice");
    const a1 = nextStep(s, challengeId, ctx());
    const r1 = submitFrame(s, a1.stepId, jpeg, ctx()).result;
    expect(r1).toMatchObject({ outcome: "fail", next: "retry", stepStatus: "issued" });
    expect(err(() => submitFrame(s, a1.stepId, jpeg, ctx())).code).toBe("INVALID_STATE"); // must call next-step first
    const a2 = nextStep(s, challengeId, ctx());
    expect(a2).toMatchObject({ stepId: a1.stepId, attemptNo: 2 });
    expect(a2.params.code).not.toBe(a1.params.code);
    expect(a2.instructionVi).toContain(a2.params.code!);
    const r2 = submitFrame(s, a2.stepId, jpeg, ctx()).result;
    expect(r2).toMatchObject({ outcome: "fail", stepStatus: "failed", next: "next_step" });
    expect(nextStep(s, challengeId, ctx()).index).toBe(1);
  });

  it("service_busy does not consume attempt (E-10)", () => {
    const { challengeId } = setup("service_busy_once");
    const a1 = nextStep(s, challengeId, ctx());
    const r = submitFrame(s, a1.stepId, jpeg, ctx()).result;
    expect(r).toMatchObject({ outcome: "unclear", next: "retry" });
    const again = nextStep(s, challengeId, ctx());
    expect(again.attemptNo).toBe(1);
    expect(again.params).toEqual(a1.params);
    expect(submitFrame(s, again.stepId, jpeg, ctx()).result.outcome).toBe("pass");
  });

  it("nextStep after deadline without frame records late and reissues (Review Focus 1)", () => {
    const { challengeId } = setup();
    const a1 = nextStep(s, challengeId, ctx());
    clock = Date.parse(a1.deadlineAt) + 60_000; // tab closed, reopened a minute later
    const a2 = nextStep(s, challengeId, ctx());
    expect(a2).toMatchObject({ stepId: a1.stepId, attemptNo: 2 });
    expect(a2.params.code).not.toBe(a1.params.code);
    expect(s.frames.filter((f) => f.stepId === a1.stepId).map((f) => f.outcome)).toEqual(["late"]);
  });

  it("invalid meta is VALIDATION_FAILED and attempt not counted (G14)", () => {
    const { challengeId } = setup();
    const a1 = nextStep(s, challengeId, ctx());
    const bad = { ...jpeg, metaRaw: JSON.stringify({ hiddenCount: 0 }) };
    expect(err(() => submitFrame(s, a1.stepId, bad, ctx())).code).toBe("VALIDATION_FAILED");
    expect(s.frames).toHaveLength(0);
    expect(nextStep(s, challengeId, ctx()).attemptNo).toBe(1);
    expect(err(() => submitFrame(s, a1.stepId, { ...jpeg, imageType: "image/png" }, ctx())).code).toBe("UNSUPPORTED_MEDIA");
    expect(err(() => submitFrame(s, a1.stepId, { ...jpeg, imageSize: 2_097_153 }, ctx())).code).toBe("PAYLOAD_TOO_LARGE");
  });
});

describe("challenges (BR-09, BR-10, G10)", () => {
  function passAll(challengeId: string) {
    for (let i = 0; i < 4; i++) {
      const st = nextStep(s, challengeId, ctx());
      submitFrame(s, st.stepId, jpeg, ctx());
    }
  }

  it("last step completes challenge and sets analyzing; nextStep on completed challenge is INVALID_STATE", () => {
    const { requestCode, challengeId } = setup();
    passAll(challengeId);
    const v = buyerView(s, requestCode, ctx());
    expect(v).toMatchObject({ status: "analyzing", buyerStatus: "under_review", activeChallengeId: null, lastChallengeStatus: "completed" });
    expect(err(() => nextStep(s, challengeId, ctx()))).toMatchObject({ status: 409, code: "INVALID_STATE" });
  });

  it("verdict appears on read after readyAt with no timers (Review Focus 2)", () => {
    const { requestCode, challengeId } = setup();
    passAll(challengeId);
    clock += 19_999;
    expect(buyerView(s, requestCode, ctx()).status).toBe("analyzing");
    clock += 30_000;
    expect(buyerView(s, requestCode, ctx()).status).toBe("awaiting_review");
  });

  it("idle 15 min expires challenge; nextStep on expired challenge is CHALLENGE_EXPIRED; activeChallengeId null; 4th challenge NO_ATTEMPTS_LEFT (E-05)", () => {
    const { requestCode, challengeId } = setup();
    nextStep(s, challengeId, ctx());
    clock += 15 * 60_000 + 1;
    const v = buyerView(s, requestCode, ctx());
    expect(v).toMatchObject({ status: "capturing", activeChallengeId: null, lastChallengeStatus: "expired", challengesUsed: 1 });
    expect(err(() => nextStep(s, challengeId, ctx()))).toMatchObject({ status: 410, code: "CHALLENGE_EXPIRED" });
    for (let i = 2; i <= 3; i++) {
      const c = startChallenge(s, requestCode, ctx());
      expect(c.attemptNo).toBe(i);
      expect(err(() => startChallenge(s, requestCode, ctx())).code).toBe("INVALID_STATE"); // one active at a time
      clock += 15 * 60_000 + 1;
      buyerView(s, requestCode, ctx());
    }
    expect(err(() => startChallenge(s, requestCode, ctx()))).toMatchObject({ status: 409, code: "NO_ATTEMPTS_LEFT" });
  });

  it("activeChallengeId null in reshoot_requested; a new challenge is allowed", () => {
    const { requestCode, challengeId } = setup();
    passAll(challengeId);
    const r = s.requests[0]!;
    r.status = "reshoot_requested";
    expect(buyerView(s, requestCode, ctx()).activeChallengeId).toBeNull();
    expect(startChallenge(s, requestCode, ctx()).attemptNo).toBe(2);
  });
});
