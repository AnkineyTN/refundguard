import type { OrderLookupResult, RequestDetail } from "@refundguard/contracts/types";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, expectTypeOf, it, vi } from "vitest";
import { ApiError } from "./errors";
import { api, type ResOf } from "./http";

const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

describe("api()", () => {
  it("fills path params and sends a JSON body", async () => {
    let seen: { url: string; ct: string | null; body: unknown } | null = null;
    server.use(
      http.post("*/api/buyer/shops/:shopId/order-lookup", async ({ request }) => {
        seen = { url: new URL(request.url).pathname, ct: request.headers.get("content-type"), body: await request.json() };
        return HttpResponse.json({ order_code: "DH-7K2Q9M", products: [] });
      }),
    );
    await api("buyer.orderLookup", { params: { shop_id: "k7m4q2xa" }, body: { order_code: "DH-7K2Q9M" } });
    expect(seen).toEqual({
      url: "/api/buyer/shops/k7m4q2xa/order-lookup",
      ct: "application/json",
      body: { order_code: "DH-7K2Q9M" },
    });
  });

  it("adds query params and skips empty ones", async () => {
    let search = "";
    server.use(
      http.get("*/api/seller/requests", ({ request }) => {
        search = new URL(request.url).search;
        return HttpResponse.json({ items: [] });
      }),
    );
    await api("seller.requests", { query: { label: "not_photo_verified", status: undefined } });
    expect(search).toBe("?label=not_photo_verified");
  });

  it("throws ApiError from the error envelope", async () => {
    server.use(
      http.post("*/api/buyer/shops/:shopId/order-lookup", () =>
        HttpResponse.json(
          { error: { code: "lookup_locked", message_vi: "Thử lại sau.", details: { retry_after_s: 540 } } },
          { status: 429 },
        ),
      ),
    );
    const err = await api("buyer.orderLookup", { params: { shop_id: "k7m4q2xa" }, body: { order_code: "X" } }).catch(
      (e: unknown) => e,
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 429, code: "lookup_locked", messageVi: "Thử lại sau.", details: { retry_after_s: 540 } });
  });

  it("maps a non-JSON error body to internal_error", async () => {
    server.use(http.get("*/api/seller/me", () => new HttpResponse("<html>bad gateway</html>", { status: 502 })));
    await expect(api("seller.me", {})).rejects.toMatchObject({ status: 502, code: "internal_error" });
  });

  it("maps a network failure to status 0", async () => {
    server.use(http.get("*/api/seller/me", () => HttpResponse.error()));
    await expect(api("seller.me", {})).rejects.toMatchObject({ status: 0, code: "internal_error" });
  });

  it("resolves 204 to undefined", async () => {
    server.use(http.delete("*/api/buyer/session/frames", () => new HttpResponse(null, { status: 204 })));
    await expect(api("buyer.deleteFrames", {})).resolves.toBeUndefined();
  });

  it("always calls fetch with cache: no-store (Safari keeps a 410 without cache headers for a year)", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(Response.json({ items: [] })));
    await api("seller.requests", {});
    await api("buyer.orderLookup", { params: { shop_id: "k7m4q2xa" }, body: { order_code: "DH-7K2Q9M" } }).catch(() => undefined);
    await api("buyer.deleteFrames", {}).catch(() => undefined);
    expect(spy).toHaveBeenCalledTimes(3);
    for (const call of spy.mock.calls) expect(call[1]).toMatchObject({ cache: "no-store" });
  });

  it("types responses from the contracts", () => {
    expectTypeOf<ResOf<"buyer.orderLookup">>().toEqualTypeOf<OrderLookupResult>();
    expectTypeOf<ResOf<"seller.decide">>().toEqualTypeOf<RequestDetail>();
    expectTypeOf<ResOf<"buyer.deleteFrames">>().toEqualTypeOf<void>();
  });
});
