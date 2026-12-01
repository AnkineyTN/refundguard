import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { lookupOrder } from "./lookup";
import { MockError } from "./state";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";

describe("lookupOrder", () => {
  it("normalizes order code", () => {
    const { state, ctx } = fixture();
    const res = lookupOrder(state, ctx, SHOP, " dh-7k2q9m ");
    expect(res.order_code).toBe("DH-7K2Q9M");
    expect(res.items).toHaveLength(2);
    expect(contractErrors("order_lookup_result", res)).toEqual([]);
  });

  it("claimed product flagged", () => {
    const { state, ctx } = fixture();
    const res = lookupOrder(state, ctx, SHOP, "DH-TRIAL2");
    expect(res.items.filter((p) => p.has_active_request)).toHaveLength(1);
  });

  it("a line carries its quantity and the price of one unit; products never repeat in an order", () => {
    const { state, ctx } = fixture();
    const res = lookupOrder(state, ctx, SHOP, "DH-CUP2X2");
    expect(res.items.map((i) => [i.item_id, i.product_name, i.quantity, i.price_vnd])).toEqual([
      ["i1", "Cốc gốm men lam", 2, 120_000],
      ["i2", "Tai nghe không dây", 1, 650_000],
    ]);
    expect(contractErrors("order_lookup_result", res)).toEqual([]);
    for (const code of ["DH-7K2Q9M", "DH-3P8XWA", "DH-CUP2X2", "DH-TRIAL2"]) {
      const ids = lookupOrder(state, ctx, SHOP, code).items.map((i) => i.product_id);
      expect(new Set(ids).size).toBe(ids.length);
    }
  });

  it("unknown shop → shop_not_found", () => {
    const { state, ctx } = fixture();
    expect(() => lookupOrder(state, ctx, "zzzzzzzz", "DH-7K2Q9M")).toThrow(expect.objectContaining({ code: "shop_not_found", status: 404 }));
  });

  it("locks after 5 misses", () => {
    const { state, ctx, tick } = fixture();
    for (let i = 0; i < 5; i++) {
      expect(() => lookupOrder(state, ctx, SHOP, `DH-NOPE${i}`)).toThrow(expect.objectContaining({ code: "order_not_found" }));
      tick(1000);
    }
    let err: unknown;
    try {
      lookupOrder(state, ctx, SHOP, "DH-7K2Q9M");
    } catch (e) {
      err = e;
    }
    expect(err).toBeInstanceOf(MockError);
    expect(err).toMatchObject({ status: 429, code: "lookup_locked" });
    expect((err as MockError).details.retry_after_s).toBeGreaterThan(0);
    tick(10 * 60 * 1000);
    expect(lookupOrder(state, ctx, SHOP, "DH-7K2Q9M").items).toHaveLength(2);
  });

  it("all products claimed → request_exists", () => {
    const { state, ctx } = fixture();
    const only = state.orders.find((o) => o.order_code === "DH-3P8XWA")!;
    only.active_requests = { [only.items[0]!.item_id]: "01KB31A2B3C4D5E6F7G8H9J0K1" };
    expect(() => lookupOrder(state, ctx, SHOP, "DH-3P8XWA")).toThrow(expect.objectContaining({ code: "request_exists", status: 409 }));
  });
});
