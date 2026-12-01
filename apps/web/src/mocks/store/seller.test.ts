import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { lookupOrder } from "./lookup";
import {
  createOrder,
  createProduct,
  createTrialOrder,
  deleteOrder,
  deleteProduct,
  listOrders,
  listProducts,
  login,
  me,
  productImageUpload,
  register,
  suggestOrderCode,
  updateOrder,
  updateProduct,
} from "./seller";
import { recordUpload } from "./session";
import { fixture } from "./testkit";

const SHOP = "k7m4q2xa";
const P1 = "01KB2X9R4M7P3Q5S8T2V6W0YZA";
const P2 = "01KB2X9T6N8Q4R6S9V3W7X1YZB";
const P3 = "01KB2XA1B2C3D4E5F6G7H8J9KM"; // Áo thun cotton xanh, 189.000

describe("seller account", () => {
  it("register → profile shop_url ends with /s/<shop_id>", () => {
    const { state, ctx } = fixture();
    const p = register(state, ctx, { full_name: "Trần Bình", phone: "0933222111", email: "binh@example.com", shop_name: "Đồ gỗ Bình", password: "matkhau123" });
    expect(contractErrors("seller_profile", p)).toEqual([]);
    expect(p.email).toBe("binh@example.com");
    expect(p.shop_url).toBe(`http://localhost/s/${p.shop_id}`);
    expect(p.shop_id).toMatch(/^[a-hjkmnp-z2-9]{8}$/);
    expect(() => register(state, ctx, { full_name: "X", phone: "0933222111", email: "x@example.com", shop_name: "Y", password: "matkhau123" })).toThrow(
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
    expect(() => createProduct(state, ctx, SHOP, { name: "Lọ hoa", price_vnd: 320_000, image_ids: [up.image_id] })).toThrow(
      expect.objectContaining({ code: "validation_failed" }),
    );
    expect(recordUpload(state, ctx, up.upload_url, 5000)).toBe(true);
    const p = createProduct(state, ctx, SHOP, { name: "Lọ hoa", price_vnd: 320_000, image_ids: [up.image_id] });
    expect(contractErrors("product", p)).toEqual([]);
    expect(p.price_vnd).toBe(320_000);
    expect(listProducts(state, ctx, SHOP).items.map((x) => x.name)).toContain("Lọ hoa");
  });
});

describe("orders", () => {
  it("creates an order of lines i1..in, visible to the buyer lookup; the total is the sum of line prices", () => {
    const { state, ctx } = fixture();
    const code = suggestOrderCode(state, ctx, SHOP).order_code;
    expect(code).toMatch(/^DH-[A-Z0-9]{6}$/);
    const o = createOrder(state, ctx, SHOP, { order_code: code, items: [{ product_id: P1 }, { product_id: P2, price_vnd: 450_000 }] });
    expect(contractErrors("order", o)).toEqual([]);
    expect(o.items).toMatchObject([
      { item_id: "i1", product_id: P1, price_vnd: 850_000 },
      { item_id: "i2", product_id: P2, price_vnd: 450_000 },
    ]);
    expect(o.order_value_vnd).toBe(1_300_000);
    expect(lookupOrder(state, ctx, SHOP, code).items).toHaveLength(2);
  });

  it("order_code_taken and product_not_found", () => {
    const { state, ctx } = fixture();
    expect(() => createOrder(state, ctx, SHOP, { order_code: "DH-7K2Q9M", items: [{ product_id: P1 }] })).toThrow(
      expect.objectContaining({ status: 409, code: "order_code_taken" }),
    );
    expect(() => createOrder(state, ctx, SHOP, { order_code: "DH-NEW001", items: [{ product_id: "01KB2XZZZZZZZZZZZZZZZZZZZZ" }] })).toThrow(
      expect.objectContaining({ status: 404, code: "product_not_found" }),
    );
  });

  it("a line has quantity (default 1) and line_value_vnd = price × quantity; the total is the sum of the lines", () => {
    const { state, ctx } = fixture();
    const o = createOrder(state, ctx, SHOP, { order_code: "DH-QTY001", items: [{ product_id: P1, quantity: 3 }, { product_id: P2, quantity: 2, price_vnd: 450_000 }, { product_id: P3 }] });
    expect(contractErrors("order", o)).toEqual([]);
    expect(o.items.map((i) => [i.quantity, i.price_vnd, i.line_value_vnd])).toEqual([
      [3, 850_000, 2_550_000],
      [2, 450_000, 900_000],
      [1, 189_000, 189_000],
    ]);
    expect(o.order_value_vnd).toBe(3_639_000);
    expect(o.has_requests).toBe(false);
  });

  it("the same product on two lines is 400 validation_failed at items.<n>.product_id; nothing is saved", () => {
    const { state, ctx } = fixture();
    const before = state.orders.length;
    expect(() => createOrder(state, ctx, SHOP, { order_code: "DH-DUP001", items: [{ product_id: P1 }, { product_id: P2 }, { product_id: P1, quantity: 2 }] })).toThrow(
      expect.objectContaining({ status: 400, code: "validation_failed", details: { fields: [expect.objectContaining({ field: "items.2.product_id" })] } }),
    );
    expect(state.orders).toHaveLength(before);
  });

  it("trial order holds 1 or 2 different sample products with quantity 1–3, no lock, and is flagged", () => {
    const { state, ctx } = fixture();
    const samples = new Set(state.products.filter((p) => p.shop_id === SHOP && p.is_sample).map((p) => p.product_id));
    const quantities = new Set<number>();
    for (let i = 0; i < 30; i++) {
      const o = createTrialOrder(state, ctx, SHOP);
      expect(contractErrors("order", o)).toEqual([]);
      expect(o).toMatchObject({ is_trial: true, has_requests: false, active_requests: [] });
      expect(o.items.length).toBeGreaterThanOrEqual(1);
      expect(o.items.length).toBeLessThanOrEqual(Math.min(2, samples.size));
      expect(new Set(o.items.map((x) => x.product_id)).size).toBe(o.items.length);
      for (const item of o.items) {
        expect(samples.has(item.product_id)).toBe(true);
        expect(item.quantity).toBeGreaterThanOrEqual(1);
        expect(item.quantity).toBeLessThanOrEqual(3);
        expect(item.line_value_vnd).toBe(item.price_vnd * item.quantity);
        quantities.add(item.quantity);
      }
    }
    expect([...quantities].sort()).toEqual([1, 2, 3]);
    expect(listOrders(state, ctx, SHOP).items.some((x) => x.is_trial)).toBe(true);
  });

  it("trial order without sample products is product_not_found", () => {
    const { state, ctx } = fixture();
    for (const p of state.products) p.is_sample = false;
    expect(() => createTrialOrder(state, ctx, SHOP)).toThrow(expect.objectContaining({ status: 404, code: "product_not_found" }));
  });

  it("order list carries active_requests, one per locked line, with item_id", () => {
    const { state, ctx } = fixture();
    const list = listOrders(state, ctx, SHOP);
    expect(contractErrors("order_list", list)).toEqual([]);
    const trial2 = list.items.find((o) => o.order_code === "DH-TRIAL2")!;
    expect(trial2.active_requests).toHaveLength(1);
    const ref = trial2.active_requests[0]!;
    expect(ref).toMatchObject({ item_id: "i1", label: "trusted" });
  });

  it("the seed has an order with a line of quantity ≥ 2, and only DH-TRIAL2 has_requests", () => {
    const { state, ctx } = fixture();
    const list = listOrders(state, ctx, SHOP).items;
    expect(list.some((o) => o.items.some((i) => i.quantity >= 2))).toBe(true);
    expect(list.filter((o) => o.has_requests).map((o) => o.order_code)).toEqual(["DH-TRIAL2"]);
    for (const o of list) expect(new Set(o.items.map((i) => i.product_id)).size).toBe(o.items.length);
  });
});

describe("product in_use, edit and delete (28, 29)", () => {
  const P_FREE = "01KB2XD5E7F9G1H3J5K7M9N1PQ";

  it("in_use is true for a product in an order and false for one in none; creating or deleting an order flips it", () => {
    const { state, ctx } = fixture();
    const inUse = () => Object.fromEntries(listProducts(state, ctx, SHOP).items.map((p) => [p.product_id, p.in_use]));
    expect(contractErrors("product_list", listProducts(state, ctx, SHOP))).toEqual([]);
    expect(inUse()).toMatchObject({ [P1]: true, [P_FREE]: false });
    createOrder(state, ctx, SHOP, { order_code: "DH-FREE01", items: [{ product_id: P_FREE }] });
    expect(inUse()[P_FREE]).toBe(true);
    deleteOrder(state, ctx, SHOP, "DH-FREE01");
    expect(inUse()[P_FREE]).toBe(false);
  });

  it("a product in no order can be edited (only the fields given) and deleted", () => {
    const { state, ctx } = fixture();
    const p = updateProduct(state, ctx, SHOP, P_FREE, { name: "Đĩa gốm men xanh", price_vnd: 300_000 });
    expect(contractErrors("product", p)).toEqual([]);
    expect(p).toMatchObject({ name: "Đĩa gốm men xanh", price_vnd: 300_000, in_use: false });
    expect(p.images).toHaveLength(1);
    expect(deleteProduct(state, ctx, SHOP, P_FREE)).toBeUndefined();
    expect(listProducts(state, ctx, SHOP).items.map((x) => x.product_id)).not.toContain(P_FREE);
  });

  it("image_ids replace the list: ids already on the product need no upload, new ids must be uploaded", () => {
    const { state, ctx } = fixture();
    const old = state.products.find((p) => p.product_id === P_FREE)!.images[0]!.image_id;
    const up = productImageUpload(state, ctx, SHOP);
    expect(() => updateProduct(state, ctx, SHOP, P_FREE, { image_ids: [old, up.image_id] })).toThrow(
      expect.objectContaining({ status: 400, code: "validation_failed", details: { fields: [expect.objectContaining({ field: "image_ids.1" })] } }),
    );
    recordUpload(state, ctx, up.upload_url, 5000);
    const p = updateProduct(state, ctx, SHOP, P_FREE, { image_ids: [up.image_id, old] });
    expect(p.images.map((i) => i.image_id)).toEqual([up.image_id, old]);
    expect(contractErrors("product", p)).toEqual([]);
  });

  it("a product in use is 409 product_in_use for edit and delete, and stays unchanged", () => {
    const { state, ctx } = fixture();
    const before = structuredClone(state.products.find((p) => p.product_id === P1));
    const conflict = expect.objectContaining({ status: 409, code: "product_in_use" });
    expect(() => updateProduct(state, ctx, SHOP, P1, { name: "Bình khác" })).toThrow(conflict);
    expect(() => deleteProduct(state, ctx, SHOP, P1)).toThrow(conflict);
    expect(state.products.find((p) => p.product_id === P1)).toEqual(before);
  });

  it("unknown product is 404 first; 409 comes before the body check (400)", () => {
    const { state, ctx } = fixture();
    const missing = "01KB2XZZZZZZZZZZZZZZZZZZZZ";
    expect(() => updateProduct(state, ctx, SHOP, missing, {})).toThrow(expect.objectContaining({ status: 404, code: "product_not_found" }));
    expect(() => deleteProduct(state, ctx, SHOP, missing)).toThrow(expect.objectContaining({ status: 404, code: "product_not_found" }));
    expect(() => updateProduct(state, ctx, SHOP, P1, {})).toThrow(expect.objectContaining({ status: 409, code: "product_in_use" }));
    expect(() => updateProduct(state, ctx, SHOP, P_FREE, {})).toThrow(expect.objectContaining({ status: 400, code: "validation_failed" }));
    expect(() => updateProduct(state, ctx, SHOP, P_FREE, { name: "" })).toThrow(expect.objectContaining({ status: 400, code: "validation_failed" }));
  });
});

describe("order edit and delete (30, 31)", () => {
  it("PUT replaces every line, assigns i1.. again and recomputes values; code, created_at and is_trial stay", () => {
    const { state, ctx } = fixture();
    const before = createOrder(state, ctx, SHOP, { order_code: "DH-EDIT01", items: [{ product_id: P1 }, { product_id: P2, quantity: 4 }] });
    ctx.now += 60_000;
    const after = updateOrder(state, ctx, SHOP, "dh-edit01", { items: [{ product_id: P3, quantity: 5 }, { product_id: P2, price_vnd: 400_000 }] });
    expect(contractErrors("order", after)).toEqual([]);
    expect(after).toMatchObject({ order_code: "DH-EDIT01", created_at: before.created_at, is_trial: false, has_requests: false });
    expect(after.items.map((i) => [i.item_id, i.product_id, i.quantity, i.line_value_vnd])).toEqual([
      ["i1", P3, 5, 945_000],
      ["i2", P2, 1, 400_000],
    ]);
    expect(after.order_value_vnd).toBe(1_345_000);
    expect(lookupOrder(state, ctx, SHOP, "DH-EDIT01").items.map((i) => i.quantity)).toEqual([5, 1]);
  });

  it("PUT with a repeated product is 400 at items.<n>.product_id and leaves the order as it was", () => {
    const { state, ctx } = fixture();
    expect(() => updateOrder(state, ctx, SHOP, "DH-7K2Q9M", { items: [{ product_id: P2 }, { product_id: P2 }] })).toThrow(
      expect.objectContaining({ status: 400, code: "validation_failed", details: { fields: [expect.objectContaining({ field: "items.1.product_id" })] } }),
    );
    expect(listOrders(state, ctx, SHOP).items.find((o) => o.order_code === "DH-7K2Q9M")!.items.map((i) => i.product_id)).toEqual([P1, P2]);
  });

  it("PUT body rules: quantity 1–99, unknown product 404, order_code in the body is 400", () => {
    const { state, ctx } = fixture();
    const bad = expect.objectContaining({ status: 400, code: "validation_failed" });
    expect(() => updateOrder(state, ctx, SHOP, "DH-7K2Q9M", { items: [{ product_id: P1, quantity: 0 }] })).toThrow(bad);
    expect(() => updateOrder(state, ctx, SHOP, "DH-7K2Q9M", { items: [{ product_id: P1, quantity: 100 }] })).toThrow(bad);
    expect(() => updateOrder(state, ctx, SHOP, "DH-7K2Q9M", { order_code: "DH-OTHER1", items: [{ product_id: P1 }] })).toThrow(bad);
    expect(() => updateOrder(state, ctx, SHOP, "DH-7K2Q9M", { items: [{ product_id: "01KB2XZZZZZZZZZZZZZZZZZZZZ" }] })).toThrow(
      expect.objectContaining({ status: 404, code: "product_not_found" }),
    );
  });

  it("an order with has_requests is 409 order_has_requests for PUT and DELETE, even after every request was reopened", () => {
    const { state, ctx } = fixture();
    const conflict = expect.objectContaining({ status: 409, code: "order_has_requests" });
    expect(() => updateOrder(state, ctx, SHOP, "DH-TRIAL2", { items: [{ product_id: P1 }] })).toThrow(conflict);
    expect(() => deleteOrder(state, ctx, SHOP, "DH-TRIAL2")).toThrow(conflict);
    const o = state.orders.find((x) => x.order_code === "DH-TRIAL2")!;
    o.active_requests = {};
    expect(() => deleteOrder(state, ctx, SHOP, "DH-TRIAL2")).toThrow(conflict);
    expect(o.items).toHaveLength(3);
  });

  it("DELETE removes an order without requests; an unknown code is 404 order_not_found (before the 409 and the body check)", () => {
    const { state, ctx } = fixture();
    expect(deleteOrder(state, ctx, SHOP, "DH-3P8XWA")).toBeUndefined();
    expect(listOrders(state, ctx, SHOP).items.map((o) => o.order_code)).not.toContain("DH-3P8XWA");
    expect(() => deleteOrder(state, ctx, SHOP, "DH-3P8XWA")).toThrow(expect.objectContaining({ status: 404, code: "order_not_found" }));
    expect(() => updateOrder(state, ctx, SHOP, "DH-NOPE00", {})).toThrow(expect.objectContaining({ status: 404, code: "order_not_found" }));
  });
});
