import type {
  Order,
  OrderCodeSuggestion,
  OrderCreateRequest,
  OrderList,
  Product,
  ProductCreateRequest,
  ProductImageUpload,
  ProductList,
  SellerLoginRequest,
  SellerProfile,
  SellerRegisterRequest,
  ShopLink,
} from "@refundguard/contracts/types";
import { absUrl, findShop, iso, MockError, newUlid, randomToken, type Ctx, type MockOrder, type MockProduct, type MockShop, type MockState } from "./state";

const SHOP_ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789";
const ORDER_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const LOGIN_WINDOW_MS = 15 * 60_000;
const LOGIN_MAX_FAILS = 5;
const IMAGE_UPLOAD_TTL_MS = 15 * 60_000;

function profile(ctx: Ctx, s: MockShop): SellerProfile {
  return { shop_id: s.shop_id, shop_name: s.shop_name, full_name: s.full_name, phone: s.phone, shop_url: absUrl(ctx, `/s/${s.shop_id}`), is_demo: s.is_demo };
}

/** Endpoint 1. */
export function register(state: MockState, ctx: Ctx, body: SellerRegisterRequest): SellerProfile {
  if (state.shops.some((s) => s.phone === body.phone)) throw new MockError(409, "phone_taken", "Số điện thoại này đã đăng ký.");
  let shopId = randomToken(ctx, 8, SHOP_ID_ALPHABET);
  while (state.shops.some((s) => s.shop_id === shopId)) shopId = randomToken(ctx, 8, SHOP_ID_ALPHABET);
  const shop: MockShop = { shop_id: shopId, shop_name: body.shop_name, full_name: body.full_name, phone: body.phone, password: body.password, is_demo: false, failed_logins: [] };
  state.shops.push(shop);
  return profile(ctx, shop);
}

/** Endpoint 2: same error for an unknown phone and a wrong password; 5 failures per phone lock 15 minutes. */
export function login(state: MockState, ctx: Ctx, body: SellerLoginRequest): SellerProfile {
  const shop = state.shops.find((s) => s.phone === body.phone);
  const invalid = new MockError(401, "invalid_credentials", "Số điện thoại hoặc mật khẩu chưa đúng.");
  if (!shop) throw invalid;
  shop.failed_logins = shop.failed_logins.filter((t) => ctx.now - t < LOGIN_WINDOW_MS);
  if (shop.failed_logins.length >= LOGIN_MAX_FAILS) {
    const retry = Math.ceil((shop.failed_logins[0]! + LOGIN_WINDOW_MS - ctx.now) / 1000);
    throw new MockError(429, "login_locked", "Bạn nhập sai quá nhiều lần. Thử lại sau ít phút.", { retry_after_s: Math.max(1, retry) });
  }
  if (shop.password !== body.password) {
    shop.failed_logins.push(ctx.now);
    throw invalid;
  }
  shop.failed_logins = [];
  return profile(ctx, shop);
}

/** Endpoint 4. */
export function me(state: MockState, ctx: Ctx, shopId: string): SellerProfile {
  return profile(ctx, findShop(state, shopId));
}

/** Endpoint 5. */
export function shopLink(state: MockState, ctx: Ctx, shopId: string): ShopLink {
  const s = findShop(state, shopId);
  return { shop_id: s.shop_id, shop_url: absUrl(ctx, `/s/${s.shop_id}`) };
}

export const referenceKey = (shopId: string, imageId: string) => `references/${shopId}/${imageId}.jpg`;
const mediaPath = (key: string) => `/__mock-s3/${encodeURIComponent(key)}`;

/** Endpoint 6: a presigned PUT for one reference photo. */
export function productImageUpload(state: MockState, ctx: Ctx, shopId: string): ProductImageUpload {
  findShop(state, shopId);
  const imageId = newUlid(ctx);
  const exp = ctx.now + IMAGE_UPLOAD_TTL_MS;
  return { image_id: imageId, upload_url: `${absUrl(ctx, mediaPath(referenceKey(shopId, imageId)))}?exp=${exp}`, content_type: "image/jpeg", expires_at: iso(exp) };
}

function productView(ctx: Ctx, p: MockProduct): Product {
  return {
    product_id: p.product_id,
    name: p.name,
    images: p.images.map((i) => ({ image_id: i.image_id, url: absUrl(ctx, i.path) })),
    created_at: p.created_at,
    is_sample: p.is_sample,
  };
}

/** Endpoint 7: every image must already be uploaded under references/{shop_id}/. */
export function createProduct(state: MockState, ctx: Ctx, shopId: string, body: ProductCreateRequest): Product {
  findShop(state, shopId);
  const missing = body.image_ids.findIndex((id) => !(referenceKey(shopId, id) in state.uploads));
  if (missing >= 0) {
    throw new MockError(400, "validation_failed", "Ảnh chưa tải lên xong.", { fields: [{ field: `image_ids.${missing}`, message_vi: "Ảnh này chưa tải lên." }] });
  }
  const p: MockProduct = {
    product_id: newUlid(ctx),
    shop_id: shopId,
    name: body.name,
    images: body.image_ids.map((image_id) => ({ image_id, path: mediaPath(referenceKey(shopId, image_id)) })),
    created_at: iso(ctx.now),
    is_sample: false,
  };
  state.products.push(p);
  return productView(ctx, p);
}

/** Endpoint 8, newest first. */
export function listProducts(state: MockState, ctx: Ctx, shopId: string): ProductList {
  const items = state.products.filter((p) => p.shop_id === shopId).sort((a, b) => b.created_at.localeCompare(a.created_at));
  return { items: items.map((p) => productView(ctx, p)) };
}

/** Endpoint 9: DH- + 6 random characters, not yet used in the shop. */
export function suggestOrderCode(state: MockState, ctx: Ctx, shopId: string): OrderCodeSuggestion {
  findShop(state, shopId);
  for (;;) {
    const code = `DH-${randomToken(ctx, 6, ORDER_CODE_ALPHABET)}`;
    if (!state.orders.some((o) => o.shop_id === shopId && o.order_code === code)) return { order_code: code };
  }
}

function orderView(state: MockState, o: MockOrder): Order {
  const active_requests = o.items.flatMap((i) => {
    const rid = o.active_requests[i.product_id];
    const r = rid ? state.requests[rid] : undefined;
    return r ? [{ request_id: r.request_id, product_id: i.product_id, status: r.status, label: r.label }] : [];
  });
  return {
    order_code: o.order_code,
    items: o.items.map((i) => ({ product_id: i.product_id, product_name: i.product_name })),
    order_value_vnd: o.order_value_vnd,
    created_at: o.created_at,
    is_trial: o.is_trial,
    active_requests,
  };
}

/** Endpoint 10 (api.md §5 "Tạo đơn"): 1–10 distinct products of this shop, in display order. */
export function createOrder(state: MockState, ctx: Ctx, shopId: string, body: OrderCreateRequest, isTrial = false): Order {
  findShop(state, shopId);
  if (new Set(body.product_ids).size !== body.product_ids.length) {
    throw new MockError(400, "validation_failed", "Mỗi sản phẩm chỉ chọn một lần trong một đơn.", {
      fields: [{ field: "product_ids", message_vi: "Có sản phẩm bị chọn trùng." }],
    });
  }
  if (state.orders.some((o) => o.shop_id === shopId && o.order_code === body.order_code)) {
    throw new MockError(409, "order_code_taken", "Mã đơn này đã có trong shop.");
  }
  const items = body.product_ids.map((id) => {
    const p = state.products.find((x) => x.shop_id === shopId && x.product_id === id);
    if (!p) throw new MockError(404, "product_not_found", "Không tìm thấy sản phẩm.");
    return { product_id: p.product_id, product_name: p.name };
  });
  const o: MockOrder = { shop_id: shopId, order_code: body.order_code, items, order_value_vnd: body.order_value_vnd, created_at: iso(ctx.now), is_trial: isTrial, active_requests: {} };
  state.orders.push(o);
  return orderView(state, o);
}

/** Endpoint 11 (api.md §5 "Đơn dùng thử"): a fresh code on 1 or 2 random sample products, so each judge gets their own order. */
export function createTrialOrder(state: MockState, ctx: Ctx, shopId: string): Order {
  const pool = state.products.filter((p) => p.shop_id === shopId && p.is_sample).map((p) => p.product_id);
  if (pool.length === 0) throw new MockError(404, "product_not_found", "Shop chưa có sản phẩm mẫu nào.");
  const want = Math.min(pool.length, 1 + Math.floor(ctx.rng.next() * 2));
  const picked: string[] = [];
  while (picked.length < want) {
    const id = pool.splice(Math.floor(ctx.rng.next() * pool.length), 1)[0]!;
    picked.push(id);
  }
  return createOrder(state, ctx, shopId, { order_code: suggestOrderCode(state, ctx, shopId).order_code, product_ids: picked, order_value_vnd: null }, true);
}

/** Endpoint 12, newest first. */
export function listOrders(state: MockState, _ctx: Ctx, shopId: string): OrderList {
  const items = state.orders.filter((o) => o.shop_id === shopId).sort((a, b) => b.created_at.localeCompare(a.created_at));
  return { items: items.map((o) => orderView(state, o)) };
}
