import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createRequest } from "./request";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const P1 = "01KB2X9R4M7P3Q5S8T2V6W0YZA";
const P2 = "01KB2X9T6N8Q4R6S9V3W7X1YZB";
const body = (over: Record<string, unknown> = {}) => ({
  order_code: "dh-7k2q9m",
  product_id: P1,
  buyer_name: "Trần Văn Minh",
  buyer_phone: "0987654321",
  complaint_text: "Bình giao tới bị mẻ một miếng ở miệng bình.",
  consent: true as const,
  ...over,
});

describe("createRequest", () => {
  it("creates a capture session for a physical damage claim", () => {
    const { state, ctx } = fixture();
    const out = createRequest(state, ctx, SHOP, body());
    expect(out.created.capture_required).toBe(true);
    expect(contractErrors("buyer_request_created", out.created)).toEqual([]);
    expect(state.requests[out.requestId]).toMatchObject({ status: "capturing", group: "physical_damage", product_id: P1 });
    expect(state.sessions[out.requestId]!.beats.map((b) => b.index)).toEqual([1, 2, 3]);
  });

  it("rejects product not in order", () => {
    const { state, ctx } = fixture();
    const before = Object.keys(state.requests).length;
    expect(() => createRequest(state, ctx, SHOP, body({ product_id: "01KB2XA1B2C3D4E5F6G7H8J9KM" }))).toThrow(
      expect.objectContaining({ status: 422, code: "product_not_in_order" }),
    );
    expect(Object.keys(state.requests)).toHaveLength(before);
    expect(state.lookupMisses).toHaveLength(0);
  });

  it("per-product request lock", () => {
    const { state, ctx } = fixture();
    createRequest(state, ctx, SHOP, body());
    expect(() => createRequest(state, ctx, SHOP, body())).toThrow(expect.objectContaining({ code: "request_exists", status: 409 }));
    expect(createRequest(state, ctx, SHOP, body({ product_id: P2 })).created.capture_required).toBe(true);
  });

  it("not_verifiable skips capture", () => {
    const { state, ctx } = fixture();
    const out = createRequest(state, ctx, SHOP, body({ complaint_text: "Shop giao thiếu một món trong đơn." }));
    expect(out.created).toEqual({ capture_required: false, capture_expires_at: null });
    expect(state.requests[out.requestId]).toMatchObject({ status: "ready", label: "not_photo_verified", group: "not_verifiable" });
    expect(state.sessions[out.requestId]).toBeUndefined();
  });

  it("unknown order → order_not_found and counts a miss", () => {
    const { state, ctx } = fixture();
    expect(() => createRequest(state, ctx, SHOP, body({ order_code: "DH-NOPE00" }))).toThrow(expect.objectContaining({ code: "order_not_found" }));
    expect(state.lookupMisses).toHaveLength(1);
  });
});
