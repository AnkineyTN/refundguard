import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { decide, deleteFrames, listRequests, reopen, requestDetail } from "./inbox";
import { lookupOrder } from "./lookup";
import { createRequest } from "./request";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const SAMPLE = "01KB30B4C6D8E0F2G4H6J8K0M2";
const body = (complaint = "Bình bị mẻ miệng.", product_id = "01KB2X9R4M7P3Q5S8T2V6W0YZA") => ({
  order_code: "DH-7K2Q9M",
  product_id,
  buyer_name: "Minh",
  buyer_phone: "0987654321",
  complaint_text: complaint,
  consent: true as const,
});

describe("request inbox", () => {
  it("lists photo requests by risk and keeps not_photo_verified in its own tab", () => {
    const { state, ctx } = fixture();
    createRequest(state, ctx, SHOP, body());
    createRequest(state, ctx, SHOP, body("Shop giao thiếu một món.", "01KB2X9T6N8Q4R6S9V3W7X1YZB"));
    const main = listRequests(state, ctx, SHOP, {});
    expect(contractErrors("request_list", main)).toEqual([]);
    expect(main.items.map((r) => r.status)).toEqual(["ready", "capturing"]);
    expect(main.items.some((r) => r.label === "not_photo_verified")).toBe(false);
    const c = listRequests(state, ctx, SHOP, { label: "not_photo_verified" });
    expect(c.items).toHaveLength(1);
    expect(c.items[0]).toMatchObject({ group: "not_verifiable", trust_score: null });
    expect(listRequests(state, ctx, SHOP, { status: "capturing" }).items).toHaveLength(1);
  });

  it("sorts needs_human, suspected_fake, need_more_evidence, trusted, then lower score first", () => {
    const { state, ctx } = fixture();
    const mk = (status: string, label: string | null, score: number | null) => {
      const id = createRequest(state, ctx, SHOP, body("Bình bị mẻ miệng.", "01KB2X9T6N8Q4R6S9V3W7X1YZB")).requestId;
      Object.assign(state.requests[id]!, { status, label, trust_score: score });
      state.orders[0]!.active_requests = {};
      ctx.now += 1000;
      return id;
    };
    const a = mk("ready", "trusted", 70);
    const b = mk("needs_human", null, null);
    const c = mk("ready", "suspected_fake", 20);
    const d = mk("ready", "trusted", 60);
    const order = listRequests(state, ctx, SHOP, {}).items.map((r) => r.request_id);
    expect(order.slice(0, 4)).toEqual([b, c, d, a]);
  });

  it("detail matches the contract and exposes per-beat frames", () => {
    const { state, ctx } = fixture();
    const d = requestDetail(state, ctx, SHOP, SAMPLE);
    expect(contractErrors("request_detail", d)).toEqual([]);
    expect(d.buyer.full_name).toBe("Lê Thị Hoa");
    expect(d.evidence_images.length).toBeGreaterThan(0);
  });

  it("another shop's request is not_found", () => {
    const { state, ctx } = fixture();
    expect(() => requestDetail(state, ctx, "zzzzzzzz", SAMPLE)).toThrow(expect.objectContaining({ code: "shop_not_found" }));
    state.shops.push({ ...state.shops[0]!, shop_id: "abcdefgh", phone: "0900000000" });
    expect(() => requestDetail(state, ctx, "abcdefgh", SAMPLE)).toThrow(expect.objectContaining({ status: 404, code: "not_found" }));
  });
});

describe("decisions", () => {
  it("decision disabled until verdict or needs_human", () => {
    const { state, ctx } = fixture();
    const id = createRequest(state, ctx, SHOP, body()).requestId;
    expect(() => decide(state, ctx, SHOP, id, { decision: "refund", note: null })).toThrow(expect.objectContaining({ status: 409, code: "invalid_state" }));
    const d = decide(state, ctx, SHOP, SAMPLE, { decision: "refund", note: "Đã chuyển khoản" });
    expect(d.decision).toMatchObject({ decision: "refund", note: "Đã chuyển khoản" });
    const again = decide(state, ctx, SHOP, SAMPLE, { decision: "reject", note: null });
    expect(again.decision!.decision).toBe("reject");
    expect(again.log.filter((l) => l.action === "decision_recorded")).toHaveLength(2);
  });

  it("reopen frees the product for a new buyer request", () => {
    const { state, ctx } = fixture();
    const trial = () => lookupOrder(state, ctx, SHOP, "DH-TRIAL2").items.find((p) => p.product_name === "Bình gốm men lam")!;
    expect(trial().has_active_request).toBe(true);
    const r = reopen(state, ctx, SHOP, SAMPLE);
    expect(r.status).toBe("reopened");
    expect(trial().has_active_request).toBe(false);
    expect(() => reopen(state, ctx, SHOP, SAMPLE)).toThrow(expect.objectContaining({ code: "invalid_state" }));
  });

  it("delete frames empties every attempt's frames", () => {
    const { state, ctx } = fixture();
    const d = deleteFrames(state, ctx, SHOP, SAMPLE);
    expect(d.frames_deleted).toBe(true);
    expect(d.capture.flatMap((b) => b.attempts.flatMap((a) => a.frames))).toEqual([]);
    expect(d.evidence_images.every((e) => e.slot.startsWith("reference"))).toBe(true);
  });
});
