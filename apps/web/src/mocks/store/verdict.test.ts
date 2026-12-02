import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createRequest } from "./request";
import { SCENARIOS, type Scenario } from "./state";
import { settle } from "./verdict";
import { fixture } from "./testkit";

function finished(scenario: Scenario, order_code = "DH-7K2Q9M", items = [{ item_id: "i1", complaint_text: "Bình bị mẻ miệng." }]) {
  const f = fixture();
  f.state.settings.scenario = scenario;
  const { requestId } = createRequest(f.state, f.ctx, "k7m4q2xa", {
    order_code,
    buyer_name: "Minh",
    buyer_email: "minh@example.com",
    consent: true,
    items: scenario === "not_verifiable" ? [{ item_id: "i1", complaint_text: "Giao thiếu một sản phẩm." }] : items,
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
    const item = req.items[0]!;
    // extra_beat stops at the first verdict and waits for the extra beat (P1).
    expect(req.status).toBe(s === "extra_beat" ? "awaiting_extra" : "ready");
    expect(contractErrors("verdict", item.verdict)).toEqual([]);
    expect(item.label).toBe(item.verdict!.label);
    expect(item.verdict).toMatchObject({ request_id: req.request_id, item_id: "i1" });
  });

  it("evidence slots name the beat roles and grid refs only point at those slots", () => {
    const v = finished("all_pass").items[0]!.verdict!;
    const slots = v.evidence_images.map((e) => e.slot);
    expect(slots).toEqual(expect.arrayContaining(["overview", "closeup", "rotate", "reference_1"]));
    for (const s of v.signals) for (const g of s.grid_refs) expect(slots).toContain(g.image);
  });

  it("wrong_gesture_twice never gives trusted", () => {
    const v = finished("wrong_gesture_twice").items[0]!.verdict!;
    expect(v.label).not.toBe("trusted");
    expect(v.hard_rules.map((h) => h.code)).toContain("challenge_failed");
  });

  it("virtual_camera is suspected_fake with the hard rule", () => {
    const v = finished("virtual_camera").items[0]!.verdict!;
    expect(v).toMatchObject({ label: "suspected_fake" });
    expect(v.hard_rules.map((h) => h.code)).toContain("virtual_camera");
  });

  it("a line with quantity 2 gets one verdict for the whole line and no sibling image", () => {
    const req = finished("all_pass", "DH-CUP2X2", [
      { item_id: "i1", complaint_text: "Cốc bị nứt ở quai." },
      { item_id: "i2", complaint_text: "Tai nghe bị mất tiếng bên trái." },
    ]);
    expect(req.items.map((i) => [i.item_label, i.quantity, i.line_value_vnd])).toEqual([
      ["Cốc gốm men lam", 2, 240_000],
      ["Tai nghe không dây", 1, 650_000],
    ]);
    for (const item of req.items) {
      expect(contractErrors("verdict", item.verdict)).toEqual([]);
      expect(item.verdict!.evidence_images.map((e) => e.slot).some((s) => s.startsWith("sibling_"))).toBe(false);
    }
  });

  it("assess_failed goes to needs_human without a verdict", () => {
    const req = finished("assess_failed");
    expect(req).toMatchObject({ status: "needs_human", items: [{ verdict: null }] });
  });

  it("not_verifiable has no verdict", () => {
    const req = finished("not_verifiable");
    expect(req).toMatchObject({ status: "ready", items: [{ label: "not_photo_verified", verdict: null, trust_score: null }] });
  });
});
