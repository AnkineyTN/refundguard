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
    expect(lookup.items.map((i) => i.product_id)).toEqual(trial.items.map((i) => i.product_id));
    expect(lookup.items.every((i) => !i.has_active_request)).toBe(true);

    const picked = lookup.items[0]!.product_id;
    await api("buyer.createRequest", {
      params: { shop_id: me.shop_id },
      body: {
        order_code: trial.order_code,
        product_id: picked,
        buyer_name: "Lê Thị Hoa",
        buyer_phone: "0901234567",
        complaint_text: "Bình bị mẻ ở miệng.",
        consent: true,
      },
    });

    const orders = await api("seller.orders", {});
    expect(contractErrors("order_list", orders)).toEqual([]);
    const row = orders.items.find((o) => o.order_code === trial.order_code)!;
    expect(row.active_requests.map((r) => r.product_id)).toEqual([picked]);
    noContractWarnings();
  });

  it("product not in order → 422 product_not_in_order; repeated product → 400 on product_ids", async () => {
    const me = await api("seller.login", { body: { phone: "0912345678", password: "demo1234" } });
    const trial = await api("seller.createTrialOrder", {});
    const err = await api("buyer.createRequest", {
      params: { shop_id: me.shop_id },
      body: {
        order_code: trial.order_code,
        product_id: "01KB2XZZZZZZZZZZZZZZZZZZZZ",
        buyer_name: "Lê Thị Hoa",
        buyer_phone: "0901234567",
        complaint_text: "Bình bị mẻ ở miệng.",
        consent: true,
      },
    }).catch((e: unknown) => e);
    expect(isApiError(err, "product_not_in_order")).toBe(true);
    expect((err as { status: number }).status).toBe(422);

    const p = trial.items[0]!.product_id;
    const dup = await api("seller.createOrder", { body: { order_code: "DH-DUP001", product_ids: [p, p], order_value_vnd: null } }).catch(
      (e: unknown) => e,
    );
    expect(isApiError(dup, "validation_failed")).toBe(true);
    noContractWarnings();
  });
});
