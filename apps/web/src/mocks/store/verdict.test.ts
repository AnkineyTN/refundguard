import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createRequest } from "./request";
import { SCENARIOS, type Scenario } from "./state";
import { settle } from "./verdict";
import { fixture } from "./testkit";

function finished(scenario: Scenario) {
  const f = fixture();
  f.state.settings.scenario = scenario;
  const { requestId } = createRequest(f.state, f.ctx, "k7m4q2xa", {
    order_code: "DH-7K2Q9M",
    product_id: "01KB2X9R4M7P3Q5S8T2V6W0YZA",
    buyer_name: "Minh",
    buyer_phone: "0987654321",
    complaint_text: scenario === "not_verifiable" ? "Giao thiếu một món." : "Bình bị mẻ miệng.",
    consent: true,
  });
  const req = f.state.requests[requestId]!;
  if (req.status === "capturing") {
    req.status = "assessing";
    req.assess_ready_at = f.ctx.now + 1000;
  }
  f.tick(1500);
  settle(f.state, f.ctx);
  return f.state.requests[requestId]!;
}

describe("verdicts by scenario", () => {
  it.each(SCENARIOS.filter((s) => s !== "not_verifiable" && s !== "assess_failed"))("%s verdict validates", (s) => {
    const req = finished(s);
    expect(req.status).toBe("ready");
    expect(contractErrors("verdict", req.verdict)).toEqual([]);
    expect(req.label).toBe(req.verdict!.label);
    expect(req.verdict!.request_id).toBe(req.request_id);
  });

  it("wrong_gesture_twice never gives trusted", () => {
    const req = finished("wrong_gesture_twice");
    expect(req.verdict!.label).not.toBe("trusted");
    expect(req.verdict!.hard_rules.map((h) => h.code)).toContain("challenge_failed");
  });

  it("virtual_camera is suspected_fake with the hard rule", () => {
    const req = finished("virtual_camera");
    expect(req.verdict).toMatchObject({ label: "suspected_fake" });
    expect(req.verdict!.hard_rules.map((h) => h.code)).toContain("virtual_camera");
  });

  it("assess_failed goes to needs_human without a verdict", () => {
    const req = finished("assess_failed");
    expect(req).toMatchObject({ status: "needs_human", verdict: null });
  });

  it("not_verifiable has no verdict", () => {
    const req = finished("not_verifiable");
    expect(req).toMatchObject({ status: "ready", label: "not_photo_verified", verdict: null, trust_score: null });
  });
});
