import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/http";
import { isApiError } from "@/api/errors";
import { contractErrors } from "@/lib/contracts";
import { clearJar } from "../jar";
import { resetStore, updateSettings } from "../store";
import { buyerHandlers } from "./buyer";
import { sellerHandlers } from "./seller";

// The mock must answer exactly what the real Lambda API will answer (docs/contracts/api.md on main),
// otherwise the web passes on MSW and breaks on `--mode real`.
const server = setupServer(...sellerHandlers, ...buyerHandlers);
const warn = vi.spyOn(console, "warn");
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  warn.mockClear();
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const noContractWarnings = () =>
  expect(warn).not.toHaveBeenCalledWith("[contract]", expect.anything(), expect.anything(), expect.anything());

describe("seller handlers follow the main contracts", () => {
  it("trial order → buyer lookup → order list carries active_requests", async () => {
    const me = await api("seller.login", { body: { phone: "0912345678", password: "demo1234" } });
    const trial = await api("seller.createTrialOrder", {});
    expect(contractErrors("order", trial)).toEqual([]);
    expect(trial.active_requests).toEqual([]);

    const lookup = await api("buyer.orderLookup", { params: { shop_id: me.shop_id }, body: { order_code: trial.order_code } });
    expect(contractErrors("order_lookup_result", lookup)).toEqual([]);
    expect(lookup.items.map((i) => i.item_id)).toEqual(trial.items.map((i) => i.item_id));
    expect(lookup.items.every((i) => !i.has_active_request)).toBe(true);

    const picked = lookup.items[0]!.item_id;
    await api("buyer.createRequest", {
      params: { shop_id: me.shop_id },
      body: {
        order_code: trial.order_code,
        buyer_name: "Lê Thị Hoa",
        buyer_email: "hoa@example.com",
        consent: true,
        items: [{ item_id: picked, complaint_text: "Bình bị mẻ ở miệng." }],
      },
    });

    const orders = await api("seller.orders", {});
    expect(contractErrors("order_list", orders)).toEqual([]);
    const row = orders.items.find((o) => o.order_code === trial.order_code)!;
    expect(row.active_requests.map((r) => r.item_id)).toEqual([picked]);
    noContractWarnings();
  });

  it("item not in order → 422 item_not_in_order; the same product on 2 lines is 400", async () => {
    const me = await api("seller.login", { body: { phone: "0912345678", password: "demo1234" } });
    const trial = await api("seller.createTrialOrder", {});
    const err = await api("buyer.createRequest", {
      params: { shop_id: me.shop_id },
      body: {
        order_code: trial.order_code,
        buyer_name: "Lê Thị Hoa",
        buyer_email: "hoa@example.com",
        consent: true,
        items: [{ item_id: "i9", complaint_text: "Bình bị mẻ ở miệng." }],
      },
    }).catch((e: unknown) => e);
    expect(isApiError(err, "item_not_in_order")).toBe(true);
    expect((err as { status: number }).status).toBe(422);

    const p = trial.items[0]!.product_id;
    const dup = await api("seller.createOrder", { body: { order_code: "DH-DUP001", items: [{ product_id: p }, { product_id: p, price_vnd: 1000 }] } }).catch((e: unknown) => e);
    expect(dup).toMatchObject({ status: 400, code: "validation_failed", details: { fields: [{ field: "items.1.product_id" }] } });
    noContractWarnings();
  });
});

const P_VASE = "01KB2X9R4M7P3Q5S8T2V6W0YZA";
const P_BOWLS = "01KB2X9T6N8Q4R6S9V3W7X1YZB";
const P_FREE = "01KB2XD5E7F9G1H3J5K7M9N1PQ";

const login = () => api("seller.login", { body: { phone: "0912345678", password: "demo1234" } });

describe("quantity, in_use and has_requests (T03)", () => {
  it("create order with quantities → every response, list and lookup on contract", async () => {
    const me = await login();
    const order = await api("seller.createOrder", { body: { order_code: "DH-QTY003", items: [{ product_id: P_VASE, quantity: 3 }, { product_id: P_BOWLS }] } });
    expect(contractErrors("order", order)).toEqual([]);
    expect(order.items.map((i) => [i.quantity, i.line_value_vnd])).toEqual([
      [3, 2_550_000],
      [1, 500_000],
    ]);
    expect(order).toMatchObject({ order_value_vnd: 3_050_000, has_requests: false });
    expect(contractErrors("order_list", await api("seller.orders", {}))).toEqual([]);
    const lookup = await api("buyer.orderLookup", { params: { shop_id: me.shop_id }, body: { order_code: "DH-QTY003" } });
    expect(contractErrors("order_lookup_result", lookup)).toEqual([]);
    expect(lookup.items.map((i) => i.quantity)).toEqual([3, 1]);
    noContractWarnings();
  });

  it("quantity 0 and 100, a repeated product and a stray order_code in PUT are 400 with fields", async () => {
    await login();
    for (const quantity of [0, 100]) {
      await expect(api("seller.createOrder", { body: { order_code: "DH-QTY004", items: [{ product_id: P_VASE, quantity }] } })).rejects.toMatchObject({
        status: 400,
        code: "validation_failed",
        details: { fields: expect.arrayContaining([expect.objectContaining({ field: "items.0.quantity" })]) },
      });
    }
    await expect(
      api("seller.createOrder", { body: { order_code: "DH-QTY004", items: [{ product_id: P_VASE }, { product_id: P_BOWLS }, { product_id: P_VASE }] } }),
    ).rejects.toMatchObject({ status: 400, code: "validation_failed", details: { fields: [{ field: "items.2.product_id" }] } });
    await expect(
      api("seller.updateOrder", { params: { order_code: "DH-7K2Q9M" }, body: { order_code: "DH-OTHER1", items: [{ product_id: P_VASE }] } as never }),
    ).rejects.toMatchObject({ status: 400, code: "validation_failed" });
  });

  it("products carry in_use; edit and delete of a free product work (28, 29), a used one is 409 product_in_use", async () => {
    await login();
    const list = await api("seller.products", {});
    expect(contractErrors("product_list", list)).toEqual([]);
    expect(Object.fromEntries(list.items.map((p) => [p.product_id, p.in_use]))).toMatchObject({ [P_VASE]: true, [P_FREE]: false });

    const edited = await api("seller.updateProduct", { params: { product_id: P_FREE }, body: { name: "Đĩa gốm men xanh", price_vnd: 300_000 } });
    expect(contractErrors("product", edited)).toEqual([]);
    expect(edited).toMatchObject({ name: "Đĩa gốm men xanh", price_vnd: 300_000, in_use: false });

    const used = await api("seller.updateProduct", { params: { product_id: P_VASE }, body: { name: "Bình khác" } }).catch((e: unknown) => e);
    expect(used).toMatchObject({ status: 409, code: "product_in_use", messageVi: "Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được" });
    await expect(api("seller.deleteProduct", { params: { product_id: P_VASE } })).rejects.toMatchObject({ status: 409, code: "product_in_use" });

    await expect(api("seller.updateProduct", { params: { product_id: P_FREE }, body: {} })).rejects.toMatchObject({ status: 400, code: "validation_failed" });
    await expect(api("seller.deleteProduct", { params: { product_id: "01KB2XZZZZZZZZZZZZZZZZZZZZ" } })).rejects.toMatchObject({ status: 404, code: "product_not_found" });
    await expect(api("seller.deleteProduct", { params: { product_id: P_FREE } })).resolves.toBeUndefined();
    expect((await api("seller.products", {})).items.map((p) => p.product_id)).not.toContain(P_FREE);
    noContractWarnings();
  });

  it("edit (30) and delete (31) an order; has_requests makes both 409 order_has_requests, also after the buyer sent a request", async () => {
    const me = await login();
    const created = await api("seller.createOrder", { body: { order_code: "DH-EDIT02", items: [{ product_id: P_VASE }] } });
    const edited = await api("seller.updateOrder", { params: { order_code: "DH-EDIT02" }, body: { items: [{ product_id: P_BOWLS, quantity: 2 }, { product_id: P_VASE, quantity: 5 }] } });
    expect(contractErrors("order", edited)).toEqual([]);
    expect(edited).toMatchObject({ order_code: "DH-EDIT02", created_at: created.created_at, order_value_vnd: 5_250_000 });
    expect(edited.items.map((i) => [i.item_id, i.product_id, i.quantity])).toEqual([
      ["i1", P_BOWLS, 2],
      ["i2", P_VASE, 5],
    ]);

    await api("buyer.createRequest", {
      params: { shop_id: me.shop_id },
      body: { order_code: "DH-EDIT02", buyer_name: "Lê Thị Hoa", buyer_email: "hoa@example.com", consent: true, items: [{ item_id: "i2", complaint_text: "Bình bị mẻ ở miệng." }] },
    });
    const row = (await api("seller.orders", {})).items.find((o) => o.order_code === "DH-EDIT02")!;
    expect(row.has_requests).toBe(true);
    const err = await api("seller.updateOrder", { params: { order_code: "DH-EDIT02" }, body: { items: [{ product_id: P_VASE }] } }).catch((e: unknown) => e);
    expect(err).toMatchObject({ status: 409, code: "order_has_requests", messageVi: "Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được" });
    await expect(api("seller.deleteOrder", { params: { order_code: "DH-EDIT02" } })).rejects.toMatchObject({ status: 409, code: "order_has_requests" });

    await expect(api("seller.deleteOrder", { params: { order_code: "dh-3p8xwa" } })).resolves.toBeUndefined();
    await expect(api("seller.deleteOrder", { params: { order_code: "DH-3P8XWA" } })).rejects.toMatchObject({ status: 404, code: "order_not_found" });
    expect((await api("seller.orders", {})).items.map((o) => o.order_code)).not.toContain("DH-3P8XWA");
    noContractWarnings();
  });

  it("requests?order_code= keeps one order's requests and validates against request_list", async () => {
    const me = await login();
    const send = (code: string, item_id: string) =>
      api("buyer.createRequest", {
        params: { shop_id: me.shop_id },
        body: { order_code: code, buyer_name: "Lê Thị Hoa", buyer_email: "hoa@example.com", consent: true, items: [{ item_id, complaint_text: "Sản phẩm bị nứt ở quai." }] },
      });
    await send("DH-7K2Q9M", "i1");
    await send("DH-CUP2X2", "i1");
    const mine = await api("seller.requests", { query: { order_code: "DH-CUP2X2" } });
    expect(contractErrors("request_list", mine)).toEqual([]);
    expect(mine.items.map((r) => r.order_code)).toEqual(["DH-CUP2X2"]);
    expect(mine.items[0]!.items[0]).toMatchObject({ quantity: 2, line_value_vnd: 240_000 });
    const all = await api("seller.requests", {});
    expect(new Set(all.items.map((r) => r.order_code))).toEqual(new Set(["DH-7K2Q9M", "DH-CUP2X2", "DH-TRIAL2"]));
    noContractWarnings();
  });
});

describe("assistant endpoint 32", () => {
  const ask = (message: string, history: { role: "user" | "assistant"; text: string }[] = []) => api("seller.assistant", { body: { message, history } });
  const signIn = () => api("seller.login", { body: { phone: "0912345678", password: "demo1234" } });

  it("needs the seller cookie (401)", async () => {
    await expect(ask("Hồ sơ nào cần xem trước?")).rejects.toSatisfy((e) => isApiError(e, "unauthenticated"));
  });

  it("answers with an AssistantReply that follows the contract", async () => {
    await signIn();
    const reply = await ask("Hồ sơ nào cần xem trước hôm nay?", [{ role: "user", text: "Chào" }, { role: "assistant", text: "Chào bạn." }]);
    expect(contractErrors("assistant_reply", reply)).toEqual([]);
    expect(reply.messages_left_today).toBe(29);
    noContractWarnings();
  });

  it("refuses a body the schema refuses (400 validation_failed): empty, blank, over 500 characters, 11 turns", async () => {
    await signIn();
    for (const body of [
      { message: "", history: [] },
      { message: "a".repeat(501), history: [] },
      { message: "ok", history: Array.from({ length: 11 }, () => ({ role: "user" as const, text: "x" })) },
    ]) {
      await expect(api("seller.assistant", { body })).rejects.toSatisfy((e) => isApiError(e, "validation_failed"));
    }
    await expect(ask("   ")).rejects.toSatisfy((e) => isApiError(e, "validation_failed"));
  });

  it.each([
    ["rate_limited", 429, "Hôm nay bạn đã hỏi đủ 30 câu."],
    ["daily_cap", 503, "Hệ thống đã đạt giới hạn trong ngày. Bạn quay lại vào ngày mai nhé."],
    ["ai_unavailable", 502, "Hệ thống đang bận. Bạn thử gửi lại sau ít phút."],
  ] as const)("outcome %s answers %i with the API's sentence and does not use up a question", async (outcome, status, messageVi) => {
    await signIn();
    updateSettings({ assistantOutcome: outcome });
    await expect(ask("Một câu")).rejects.toMatchObject({ status, messageVi });
    updateSettings({ assistantOutcome: "ok" });
    expect((await ask("Một câu")).messages_left_today).toBe(29);
  });

  it("outcome network fails like a lost connection (status 0)", async () => {
    await signIn();
    updateSettings({ assistantOutcome: "network" });
    await expect(ask("Một câu")).rejects.toMatchObject({ status: 0 });
  });

  it("the 31st question of the day is 429", async () => {
    await signIn();
    for (let n = 0; n < 30; n++) await ask("Câu hỏi");
    await expect(ask("Câu hỏi nữa")).rejects.toSatisfy((e) => isApiError(e, "rate_limited"));
  });
});
