import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createRequest } from "./request";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const DAMAGE = "Bình giao tới bị mẻ một miếng ở miệng bình.";
const body = (over: Record<string, unknown> = {}) => ({
  order_code: "dh-7k2q9m",
  buyer_name: "Trần Văn Minh",
  buyer_email: "Minh.Tran@example.com",
  consent: true as const,
  items: [{ item_id: "i1", complaint_text: DAMAGE }],
  ...over,
});

describe("createRequest", () => {
  it("creates a 3-beat capture session for one physical damage item", () => {
    const { state, ctx } = fixture();
    const out = createRequest(state, ctx, SHOP, body());
    expect(out.created.capture_required).toBe(true);
    expect(contractErrors("buyer_request_created", out.created)).toEqual([]);
    const req = state.requests[out.requestId]!;
    expect(req).toMatchObject({ status: "capturing", buyer: { email: "minh.tran@example.com" } });
    expect(req.items).toMatchObject([{ item_id: "i1", group: "physical_damage", damage_location_vi: "miệng bình" }]);
    expect(state.sessions[out.requestId]!.beats.map((b) => b.role)).toEqual(["overview", "closeup", "rotate"]);
  });

  it("beats = ceil(n/4) + n + 1, one overview per group of 4", () => {
    const { state, ctx } = fixture();
    const order = state.orders.find((o) => o.order_code === "DH-7K2Q9M")!;
    order.items = Array.from({ length: 5 }, (_, n) => ({ ...order.items[0]!, item_id: `i${n + 1}` }));
    const out = createRequest(state, ctx, SHOP, body({ items: order.items.map((i) => ({ item_id: i.item_id, complaint_text: DAMAGE })) }));
    const beats = state.sessions[out.requestId]!.beats;
    expect(beats).toHaveLength(Math.ceil(5 / 4) + 5 + 1);
    expect(beats.map((b) => b.role)).toEqual(["overview", "closeup", "closeup", "closeup", "closeup", "overview", "closeup", "rotate"]);
    expect(beats[0]!.item_ids).toEqual(["i1", "i2", "i3", "i4"]);
    expect(beats[5]!.item_ids).toEqual(["i5"]);
    expect(beats[7]!.item_ids).toHaveLength(1);
  });

  it("item_label is the product name, the line keeps quantity and line_value_vnd, only groups (a) and (b) are photographed", () => {
    const { state, ctx } = fixture();
    const out = createRequest(
      state,
      ctx,
      SHOP,
      body({
        order_code: "DH-CUP2X2",
        items: [
          { item_id: "i1", complaint_text: "Cốc bị nứt ở quai." },
          { item_id: "i2", complaint_text: "Shop giao thiếu tai nghe." },
        ],
      }),
    );
    const req = state.requests[out.requestId]!;
    expect(req.items.map((i) => i.item_label)).toEqual(["Cốc gốm men lam", "Tai nghe không dây"]);
    expect(req.items.map((i) => [i.quantity, i.line_value_vnd])).toEqual([
      [2, 240_000],
      [1, 650_000],
    ]);
    expect(req.items.map((i) => i.label)).toEqual([null, "not_photo_verified"]);
    expect(state.sessions[out.requestId]!.beats.every((b) => b.item_ids.every((id) => id === "i1"))).toBe(true);
  });

  it("sending a request sets has_requests on the order, and it stays set after the seller reopens", () => {
    const { state, ctx } = fixture();
    const order = state.orders.find((o) => o.order_code === "DH-7K2Q9M")!;
    expect(order.has_requests).toBe(false);
    const out = createRequest(state, ctx, SHOP, body());
    expect(order.has_requests).toBe(true);
    for (const i of Object.keys(order.active_requests)) delete order.active_requests[i];
    state.requests[out.requestId]!.status = "reopened";
    expect(order.has_requests).toBe(true);
  });

  it("item not in order → 422 item_not_in_order, nothing locked, no miss", () => {
    const { state, ctx } = fixture();
    const before = Object.keys(state.requests).length;
    expect(() => createRequest(state, ctx, SHOP, body({ items: [{ item_id: "i9", complaint_text: DAMAGE }] }))).toThrow(
      expect.objectContaining({ status: 422, code: "item_not_in_order" }),
    );
    expect(Object.keys(state.requests)).toHaveLength(before);
    expect(state.lookupMisses).toHaveLength(0);
  });

  it("repeated item_id → 400 validation_failed", () => {
    const { state, ctx } = fixture();
    const items = [
      { item_id: "i1", complaint_text: DAMAGE },
      { item_id: "i1", complaint_text: DAMAGE },
    ];
    expect(() => createRequest(state, ctx, SHOP, body({ items }))).toThrow(expect.objectContaining({ status: 400, code: "validation_failed" }));
  });

  it("per-line lock: the same line twice is 409, the other line still works", () => {
    const { state, ctx } = fixture();
    createRequest(state, ctx, SHOP, body());
    expect(() => createRequest(state, ctx, SHOP, body())).toThrow(expect.objectContaining({ code: "request_exists", status: 409 }));
    const second = createRequest(state, ctx, SHOP, body({ items: [{ item_id: "i2", complaint_text: "Một chén bị vỡ đôi." }] }));
    expect(second.created.capture_required).toBe(true);
    const order = state.orders.find((o) => o.order_code === "DH-7K2Q9M")!;
    expect(Object.keys(order.active_requests).sort()).toEqual(["i1", "i2"]);
  });

  it("every item group (c) skips capture", () => {
    const { state, ctx } = fixture();
    const out = createRequest(state, ctx, SHOP, body({ items: [{ item_id: "i1", complaint_text: "Shop giao thiếu một sản phẩm trong đơn." }] }));
    expect(out.created).toEqual({ capture_required: false, capture_expires_at: null });
    expect(state.requests[out.requestId]).toMatchObject({ status: "ready", items: [{ label: "not_photo_verified", group: "not_verifiable" }] });
    expect(state.sessions[out.requestId]).toBeUndefined();
  });

  it("unknown order → order_not_found and counts a miss", () => {
    const { state, ctx } = fixture();
    expect(() => createRequest(state, ctx, SHOP, body({ order_code: "DH-NOPE00" }))).toThrow(expect.objectContaining({ code: "order_not_found" }));
    expect(state.lookupMisses).toHaveLength(1);
  });
});
