import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { lookupOrder } from "./lookup";
import {
  createOrder,
  createProduct,
  createTrialOrder,
  listOrders,
  listProducts,
  login,
  me,
  productImageUpload,
  register,
  suggestOrderCode,
} from "./seller";
import { recordUpload } from "./session";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const P1 = "01KB2X9R4M7P3Q5S8T2V6W0YZA";
const P2 = "01KB2X9T6N8Q4R6S9V3W7X1YZB";

describe("seller account", () => {
  it("register → profile shop_url ends with /s/<shop_id>", () => {
    const { state, ctx } = fixture();
    const p = register(state, ctx, { full_name: "Trần Bình", phone: "0933222111", shop_name: "Đồ gỗ Bình", password: "matkhau123" });
    expect(contractErrors("seller_profile", p)).toEqual([]);
    expect(p.shop_url).toBe(`http://localhost/s/${p.shop_id}`);
    expect(p.shop_id).toMatch(/^[a-hjkmnp-z2-9]{8}$/);
    expect(() => register(state, ctx, { full_name: "X", phone: "0933222111", shop_name: "Y", password: "matkhau123" })).toThrow(
      expect.objectContaining({ status: 409, code: "phone_taken" }),
    );
  });

  it("login: wrong password is invalid_credentials; 5 failures lock 15 minutes", () => {
    const { state, ctx, tick } = fixture();
    expect(login(state, ctx, { phone: "0912345678", password: "demo1234" }).shop_id).toBe(SHOP);
    for (let i = 0; i < 5; i++) expect(() => login(state, ctx, { phone: "0912345678", password: "sai" })).toThrow(expect.objectContaining({ code: "invalid_credentials", status: 401 }));
    expect(() => login(state, ctx, { phone: "0912345678", password: "demo1234" })).toThrow(expect.objectContaining({ code: "login_locked", status: 429 }));
    tick(15 * 60_000 + 1);
    expect(login(state, ctx, { phone: "0912345678", password: "demo1234" }).shop_id).toBe(SHOP);
    expect(() => login(state, ctx, { phone: "0999999999", password: "x" })).toThrow(expect.objectContaining({ code: "invalid_credentials" }));
  });

  it("me returns the demo profile", () => {
    const { state, ctx } = fixture();
    expect(me(state, ctx, SHOP)).toMatchObject({ shop_name: "Gốm Lan Bát Tràng", is_demo: true });
  });
});

describe("products", () => {
  it("uploads a reference image through presign and creates a product", () => {
    const { state, ctx } = fixture();
    const up = productImageUpload(state, ctx, SHOP);
    expect(contractErrors("product_image_upload", up)).toEqual([]);
    expect(() => createProduct(state, ctx, SHOP, { name: "Lọ hoa", image_ids: [up.image_id] })).toThrow(expect.objectContaining({ code: "validation_failed" }));
    expect(recordUpload(state, ctx, up.upload_url, 5000)).toBe(true);
    const p = createProduct(state, ctx, SHOP, { name: "Lọ hoa", image_ids: [up.image_id] });
    expect(contractErrors("product", p)).toEqual([]);
    expect(listProducts(state, ctx, SHOP).items.map((x) => x.name)).toContain("Lọ hoa");
  });
});

describe("orders", () => {
  it("creates an order with several products, visible to the buyer lookup", () => {
    const { state, ctx } = fixture();
    const code = suggestOrderCode(state, ctx, SHOP).order_code;
    expect(code).toMatch(/^DH-[A-Z0-9]{6}$/);
    const o = createOrder(state, ctx, SHOP, { order_code: code, product_ids: [P1, P2], order_value_vnd: 500000 });
    expect(contractErrors("order", o)).toEqual([]);
    expect(o.items.map((i) => i.product_id)).toEqual([P1, P2]);
    expect(lookupOrder(state, ctx, SHOP, code).items).toHaveLength(2);
  });

  it("order_code_taken and product_not_found", () => {
    const { state, ctx } = fixture();
    expect(() => createOrder(state, ctx, SHOP, { order_code: "DH-7K2Q9M", product_ids: [P1], order_value_vnd: null })).toThrow(
      expect.objectContaining({ status: 409, code: "order_code_taken" }),
    );
    expect(() => createOrder(state, ctx, SHOP, { order_code: "DH-NEW001", product_ids: ["01KB2XZZZZZZZZZZZZZZZZZZZZ"], order_value_vnd: null })).toThrow(
      expect.objectContaining({ status: 404, code: "product_not_found" }),
    );
  });

  it("repeated product_id is 400 validation_failed on product_ids (api.md §5 Tạo đơn)", () => {
    const { state, ctx } = fixture();
    const before = state.orders.length;
    expect(() => createOrder(state, ctx, SHOP, { order_code: "DH-DUP001", product_ids: [P1, P1], order_value_vnd: null })).toThrow(
      expect.objectContaining({ status: 400, code: "validation_failed", details: { fields: [expect.objectContaining({ field: "product_ids" })] } }),
    );
    expect(state.orders).toHaveLength(before);
  });

  it("trial order holds 1 or 2 sample products, no lock, and is flagged", () => {
    const { state, ctx } = fixture();
    const samples = new Set(state.products.filter((p) => p.shop_id === SHOP && p.is_sample).map((p) => p.product_id));
    for (let i = 0; i < 10; i++) {
      const o = createTrialOrder(state, ctx, SHOP);
      expect(contractErrors("order", o)).toEqual([]);
      expect(o).toMatchObject({ is_trial: true, active_requests: [] });
      expect(o.items.length).toBeGreaterThanOrEqual(1);
      expect(o.items.length).toBeLessThanOrEqual(Math.min(2, samples.size));
      expect(new Set(o.items.map((x) => x.product_id)).size).toBe(o.items.length);
      for (const item of o.items) expect(samples.has(item.product_id)).toBe(true);
    }
    expect(listOrders(state, ctx, SHOP).items.some((x) => x.is_trial)).toBe(true);
  });

  it("trial order without sample products is product_not_found", () => {
    const { state, ctx } = fixture();
    for (const p of state.products) p.is_sample = false;
    expect(() => createTrialOrder(state, ctx, SHOP)).toThrow(expect.objectContaining({ status: 404, code: "product_not_found" }));
  });

  it("order list carries active_requests, one per locked item, with product_id", () => {
    const { state, ctx } = fixture();
    const list = listOrders(state, ctx, SHOP);
    expect(contractErrors("order_list", list)).toEqual([]);
    const trial2 = list.items.find((o) => o.order_code === "DH-TRIAL2")!;
    expect(trial2.active_requests).toHaveLength(1);
    const ref = trial2.active_requests[0]!;
    expect(trial2.items.map((i) => i.product_id)).toContain(ref.product_id);
  });
});
