import type { OrderLookupResult } from "@refundguard/contracts/types";
import { absUrl, findShop, LIMITS, MockError, type Ctx, type MockOrder, type MockState } from "./state";

export function normalizeOrderCode(raw: string): string {
  return raw.replace(/\s+/g, "").toUpperCase();
}

/** docs/contracts/api.md §2: 5 wrong lookups per IP in 10 minutes; from the 6th lookup on, right or wrong, 429. */
export function assertNotLocked(state: MockState, ctx: Ctx): void {
  state.lookupMisses = state.lookupMisses.filter((t) => ctx.now - t < LIMITS.lookupWindowMs);
  if (state.lookupMisses.length >= LIMITS.lookupMaxMisses) {
    const retryMs = state.lookupMisses[0]! + LIMITS.lookupWindowMs - ctx.now;
    throw new MockError(429, "lookup_locked", "Bạn đã nhập sai mã đơn quá nhiều lần. Thử lại sau ít phút.", {
      retry_after_s: Math.max(1, Math.ceil(retryMs / 1000)),
    });
  }
}

/** Finds the order of a shop by a raw (un-normalized) code; a miss is counted against the lookup lock. */
export function findOrder(state: MockState, ctx: Ctx, shopId: string, rawCode: string): MockOrder {
  findShop(state, shopId);
  assertNotLocked(state, ctx);
  const code = normalizeOrderCode(rawCode);
  const order = state.orders.find((o) => o.shop_id === shopId && o.order_code === code);
  if (!order) {
    state.lookupMisses.push(ctx.now);
    throw new MockError(404, "order_not_found", "Không tìm thấy mã đơn này trong shop. Bạn kiểm tra lại mã đơn.");
  }
  return order;
}

/** Endpoint 19 (api.md §6 "Tra mã đơn"): the order's items in display order; 409 when every item already has a request. */
export function lookupOrder(state: MockState, ctx: Ctx, shopId: string, rawCode: string): OrderLookupResult {
  const order = findOrder(state, ctx, shopId, rawCode);
  const items = order.items.map((item) => {
    const p = state.products.find((x) => x.product_id === item.product_id);
    return {
      item_id: item.item_id,
      product_id: item.product_id,
      product_name: item.product_name,
      price_vnd: item.price_vnd,
      quantity: item.quantity,
      images: (p?.images ?? []).map((img) => ({ url: absUrl(ctx, img.path) })),
      has_active_request: item.item_id in order.active_requests,
    };
  });
  if (items.every((i) => i.has_active_request)) {
    throw new MockError(409, "request_exists", "Mọi món trong đơn này đã được gửi yêu cầu hoàn hàng.");
  }
  return { order_code: order.order_code, items };
}
