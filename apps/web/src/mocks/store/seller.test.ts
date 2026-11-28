import { describe, expect, it } from "vitest";
import type { Ctx } from "./buyer";
import { createRng } from "./rng";
import { seed } from "./seed";
import {
  createProduct,
  decide,
  demoLogin,
  listRequests,
  login,
  patchBatchAlert,
  patchProduct,
  requestDetail,
  retryAnalysis,
  stats,
} from "./seller";
import { MockError, type MockState } from "./state";

const ctx: Ctx = { now: Date.now(), rng: createRng("s"), origin: "https://x" };
const url = (u: string) => u;
function err(fn: () => unknown): MockError {
  try {
    fn();
  } catch (e) {
    if (e instanceof MockError) return e;
    throw e;
  }
  throw new Error("expected MockError");
}
function loggedIn(): MockState {
  const s = seed();
  demoLogin(s);
  return s;
}

describe("seller rules", () => {
  it("login checks credentials; endpoints need a session", () => {
    const s = seed();
    expect(err(() => stats(s, ctx)).code).toBe("UNAUTHENTICATED");
    expect(err(() => login(s, { email: "demo@refundguard.local", password: "x" })).code).toBe("UNAUTHENTICATED");
    expect(login(s, { email: "Demo@RefundGuard.local", password: "demo1234" }).shopName).toBe("Cửa hàng Demo");
  });

  it("stats counts by status and open batch alerts", () => {
    const s = loggedIn();
    expect(stats(s, ctx)).toMatchObject({ byStatus: { awaiting_review: 3, accepted: 0 }, openBatchAlerts: 1 });
  });

  it("list carries score, label and flags; detail exposes frameId and frame_refs that match", () => {
    const s = loggedIn();
    const list = listRequests(s, { status: "awaiting_review" }, ctx);
    expect(list.items[0]).toMatchObject({ label: "accept", flags: { batchAlertId: "alert_mug_crack", lowConfidence: false } });
    const d = requestDetail(s, list.items[0]!.id, ctx, url);
    const frameIds = d.challenges.flatMap((c) => c.steps.flatMap((st) => st.frames.map((f) => f.frameId)));
    for (const ref of d.verdict!.signals.flatMap((x) => x.frame_refs)) expect(frameIds).toContain(ref);
    expect(d).toMatchObject({ canReshoot: true, buyerInputVerified: false, batchAlert: { requestCount: 3 } });
  });

  it("reshoot only when challengeCount < 3 (BR-13, E-06)", () => {
    const s = loggedIn();
    const r = s.requests[0]!;
    r.challengeCount = 3;
    expect(requestDetail(s, r.id, ctx, url).canReshoot).toBe(false);
    expect(err(() => decide(s, r.id, { decision: "reshoot", messageToBuyer: "" }, ctx))).toMatchObject({ status: 409, code: "NO_ATTEMPTS_LEFT" });
    r.challengeCount = 1;
    expect(decide(s, r.id, { decision: "reshoot", messageToBuyer: "Chụp rõ hơn" }, ctx)).toEqual({ status: "reshoot_requested" });
    expect(r.sellerMessage).toBe("Chụp rõ hơn");
    expect(err(() => decide(s, r.id, { decision: "accept", messageToBuyer: "" }, ctx)).code).toBe("INVALID_STATE");
  });

  it("analysis_failed can be retried or decided manually", () => {
    const s = loggedIn();
    const [a, b] = s.requests;
    a!.status = "analysis_failed";
    b!.status = "analysis_failed";
    expect(retryAnalysis(s, a!.id, ctx)).toEqual({ status: "analyzing" });
    expect(err(() => retryAnalysis(s, a!.id, ctx)).code).toBe("INVALID_STATE");
    expect(decide(s, b!.id, { decision: "reject", messageToBuyer: "" }, ctx).status).toBe("rejected");
  });

  it("duplicate SKU is ALREADY_EXISTS with details.field; PATCH returns the product", () => {
    const s = loggedIn();
    expect(err(() => createProduct(s, { sku: "mug-01", name: "X", description: "", isActive: true }, ctx, url))).toMatchObject({
      status: 409,
      code: "ALREADY_EXISTS",
      details: { field: "sku" },
    });
    expect(patchProduct(s, "prod_mug", { isActive: false }, url)).toMatchObject({ sku: "MUG-01", isActive: false });
  });

  it("batch alert PATCH returns the BatchAlert", () => {
    const s = loggedIn();
    expect(patchBatchAlert(s, "alert_mug_crack", { status: "confirmed" })).toMatchObject({ status: "confirmed", product: { sku: "MUG-01" } });
  });
});
