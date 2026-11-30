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

  it("item not in order → 422 item_not_in_order; the same product on 2 lines is allowed", async () => {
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
    const dup = await api("seller.createOrder", { body: { order_code: "DH-DUP001", items: [{ product_id: p }, { product_id: p, price_vnd: 1000 }] } });
    expect(contractErrors("order", dup)).toEqual([]);
    expect(dup.items.map((i) => i.item_id)).toEqual(["i1", "i2"]);
    noContractWarnings();
  });
});
