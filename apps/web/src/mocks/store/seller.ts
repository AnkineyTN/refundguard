import type {
  Order,
  OrderCodeSuggestion,
  OrderCreateRequest,
  OrderList,
  OrderUpdateRequest,
  Product,
  ProductCreateRequest,
  ProductImageUpload,
  ProductList,
  ProductUpdateRequest,
  SellerLoginRequest,
  SellerProfile,
  SellerRegisterRequest,
  ShopLink,
} from "@refundguard/contracts/types";
import { normalizeOrderCode } from "./lookup";
import { absUrl, findShop, iso, MockError, newUlid, randomToken, type Ctx, type MockOrder, type MockOrderItem, type MockProduct, type MockShop, type MockState } from "./state";
import { contractBody } from "./validate";

const SHOP_ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789";
const ORDER_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const LOGIN_WINDOW_MS = 15 * 60_000;
const LOGIN_MAX_FAILS = 5;
const IMAGE_UPLOAD_TTL_MS = 15 * 60_000;

function profile(ctx: Ctx, s: MockShop): SellerProfile {
  return {
    shop_id: s.shop_id,
    shop_name: s.shop_name,
    full_name: s.full_name,
    phone: s.phone,
    email: s.email,
    shop_url: absUrl(ctx, `/s/${s.shop_id}`),
    is_demo: s.is_demo,
  };
}

/** Endpoint 1. */
export function register(state: MockState, ctx: Ctx, body: SellerRegisterRequest): SellerProfile {
  if (state.shops.some((s) => s.phone === body.phone)) throw new MockError(409, "phone_taken", "Số điện thoại này đã đăng ký.");
  let shopId = randomToken(ctx, 8, SHOP_ID_ALPHABET);
  while (state.shops.some((s) => s.shop_id === shopId)) shopId = randomToken(ctx, 8, SHOP_ID_ALPHABET);
  const shop: MockShop = {
    shop_id: shopId,
    shop_name: body.shop_name,
    full_name: body.full_name,
    phone: body.phone,
    email: body.email.toLowerCase(),
    password: body.password,
    is_demo: false,
    failed_logins: [],
  };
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

/** A product is in use while at least one existing order of the shop has a line for it (docs/contracts/data.md, `products`). */
const productInUse = (state: MockState, p: MockProduct): boolean =>
  state.orders.some((o) => o.shop_id === p.shop_id && o.items.some((i) => i.product_id === p.product_id));

function productView(state: MockState, ctx: Ctx, p: MockProduct): Product {
  return {
    product_id: p.product_id,
    name: p.name,
    price_vnd: p.price_vnd,
    images: p.images.map((i) => ({ image_id: i.image_id, url: absUrl(ctx, i.path) })),
    created_at: p.created_at,
    is_sample: p.is_sample,
    in_use: productInUse(state, p),
  };
}

/** Every image id must already be uploaded under references/{shop_id}/ (ids in `known` were checked when first attached). */
function assertUploaded(state: MockState, shopId: string, ids: readonly string[], known: readonly string[] = []): void {
  const missing = ids.findIndex((id) => !known.includes(id) && !(referenceKey(shopId, id) in state.uploads));
  if (missing >= 0) {
    throw new MockError(400, "validation_failed", "Ảnh chưa tải lên xong.", { fields: [{ field: `image_ids.${missing}`, message_vi: "Ảnh này chưa tải lên." }] });
  }
}

/** Endpoint 7: every image must already be uploaded under references/{shop_id}/. */
export function createProduct(state: MockState, ctx: Ctx, shopId: string, body: ProductCreateRequest): Product {
  findShop(state, shopId);
  assertUploaded(state, shopId, body.image_ids);
  const p: MockProduct = {
    product_id: newUlid(ctx),
    shop_id: shopId,
    name: body.name,
    price_vnd: body.price_vnd,
    images: body.image_ids.map((image_id) => ({ image_id, path: mediaPath(referenceKey(shopId, image_id)) })),
    created_at: iso(ctx.now),
    is_sample: false,
  };
  state.products.push(p);
  return productView(state, ctx, p);
}

/** Endpoint 8, newest first. */
export function listProducts(state: MockState, ctx: Ctx, shopId: string): ProductList {
  const items = state.products.filter((p) => p.shop_id === shopId).sort((a, b) => b.created_at.localeCompare(a.created_at));
  return { items: items.map((p) => productView(state, ctx, p)) };
}

/** 404 product_not_found, then 409 product_in_use (api.md §5 "Sửa và xóa (28–31)": existence, then the 409 condition, then the body). */
function editableProduct(state: MockState, shopId: string, productId: string): MockProduct {
  findShop(state, shopId);
  const p = state.products.find((x) => x.shop_id === shopId && x.product_id === productId);
  if (!p) throw new MockError(404, "product_not_found", "Không tìm thấy sản phẩm.");
  if (productInUse(state, p)) throw new MockError(409, "product_in_use", "Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được");
  return p;
}

/** Endpoint 28: changes only the fields present; `image_ids` replaces the whole list, and only new ids must be uploaded. The body is checked last, so it arrives unparsed. */
export function updateProduct(state: MockState, ctx: Ctx, shopId: string, productId: string, raw: unknown): Product {
  const p = editableProduct(state, shopId, productId);
  const body = contractBody<ProductUpdateRequest>("product_update_request", raw);
  if (body.image_ids) assertUploaded(state, shopId, body.image_ids, p.images.map((i) => i.image_id));
  if (body.name !== undefined) p.name = body.name;
  if (body.price_vnd !== undefined) p.price_vnd = body.price_vnd;
  if (body.image_ids) {
    const old = new Map(p.images.map((i) => [i.image_id, i.path]));
    p.images = body.image_ids.map((image_id) => ({ image_id, path: old.get(image_id) ?? mediaPath(referenceKey(shopId, image_id)) }));
  }
  return productView(state, ctx, p);
}

/** Endpoint 29: the reference photos stay in storage (the real API leaves them to a lifecycle rule). */
export function deleteProduct(state: MockState, _ctx: Ctx, shopId: string, productId: string): void {
  const p = editableProduct(state, shopId, productId);
  state.products.splice(state.products.indexOf(p), 1);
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
    const rid = o.active_requests[i.item_id];
    const r = rid ? state.requests[rid] : undefined;
    const line = r?.items.find((x) => x.item_id === i.item_id);
    return r ? [{ request_id: r.request_id, item_id: i.item_id, status: r.status, label: line?.label ?? null }] : [];
  });
  return {
    order_code: o.order_code,
    items: o.items.map((i) => ({ ...i })),
    order_value_vnd: o.order_value_vnd,
    created_at: o.created_at,
    is_trial: o.is_trial,
    has_requests: o.has_requests,
    active_requests,
  };
}

/**
 * The lines of an order from OrderCreateRequest.items (create and update share the rules, api.md §5 "Tạo đơn"):
 * each a different product of the shop (a repeat is 400 validation_failed on items.<n>.product_id), quantity 1–99
 * (default 1), price_vnd of ONE unit (default: the product's price), line_value_vnd = price × quantity, item_id i1..i10.
 */
function buildLines(state: MockState, shopId: string, items: OrderCreateRequest["items"]): MockOrderItem[] {
  const seen = new Set<string>();
  return items.map((line, n) => {
    if (seen.has(line.product_id)) {
      throw new MockError(400, "validation_failed", "Mỗi sản phẩm chỉ được có một dòng trong đơn.", {
        fields: [{ field: `items.${n}.product_id`, message_vi: "Sản phẩm này đã có trong đơn." }],
      });
    }
    seen.add(line.product_id);
    const p = state.products.find((x) => x.shop_id === shopId && x.product_id === line.product_id);
    if (!p) throw new MockError(404, "product_not_found", "Không tìm thấy sản phẩm.");
    const price_vnd = line.price_vnd ?? p.price_vnd;
    const quantity = line.quantity ?? 1;
    return { item_id: `i${n + 1}`, product_id: p.product_id, product_name: p.name, price_vnd, quantity, line_value_vnd: price_vnd * quantity };
  });
}

const orderTotal = (items: readonly MockOrderItem[]): number => items.reduce((sum, i) => sum + i.line_value_vnd, 0);

/** Endpoint 10 (api.md §5 "Tạo đơn"): 1–10 lines in display order; the server sums order_value_vnd. */
export function createOrder(state: MockState, ctx: Ctx, shopId: string, body: OrderCreateRequest, isTrial = false): Order {
  findShop(state, shopId);
  if (state.orders.some((o) => o.shop_id === shopId && o.order_code === body.order_code)) {
    throw new MockError(409, "order_code_taken", "Mã đơn này đã có trong shop.");
  }
  const items = buildLines(state, shopId, body.items);
  const o: MockOrder = {
    shop_id: shopId,
    order_code: body.order_code,
    items,
    order_value_vnd: orderTotal(items),
    created_at: iso(ctx.now),
    is_trial: isTrial,
    has_requests: false,
    active_requests: {},
  };
  state.orders.push(o);
  return orderView(state, o);
}

/**
 * Endpoint 11 (api.md §5 "Đơn dùng thử"): a fresh code on 1 or 2 different random sample products, quantity 1–3 each,
 * so each judge gets their own order.
 */
export function createTrialOrder(state: MockState, ctx: Ctx, shopId: string): Order {
  const pool = state.products.filter((p) => p.shop_id === shopId && p.is_sample).map((p) => p.product_id);
  if (pool.length === 0) throw new MockError(404, "product_not_found", "Shop chưa có sản phẩm mẫu để tạo đơn dùng thử.");
  const want = Math.min(pool.length, 1 + Math.floor(ctx.rng.next() * 2));
  const picked: string[] = [];
  while (picked.length < want) picked.push(pool.splice(Math.floor(ctx.rng.next() * pool.length), 1)[0]!);
  const code = suggestOrderCode(state, ctx, shopId).order_code;
  const items = picked.map((product_id) => ({ product_id, quantity: 1 + Math.floor(ctx.rng.next() * 3) }));
  return createOrder(state, ctx, shopId, { order_code: code, items }, true);
}

/** 404 order_not_found, then 409 order_has_requests (existence, then the 409 condition, then the body). */
function editableOrder(state: MockState, shopId: string, rawCode: string): MockOrder {
  findShop(state, shopId);
  const code = normalizeOrderCode(rawCode);
  const o = state.orders.find((x) => x.shop_id === shopId && x.order_code === code);
  if (!o) throw new MockError(404, "order_not_found", "Không tìm thấy đơn hàng.");
  if (o.has_requests) throw new MockError(409, "order_has_requests", "Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được");
  return o;
}

/**
 * Endpoint 30: replaces every line by the new list, assigns item_id again and recomputes the values; order_code,
 * created_at and is_trial stay. The body is checked last, so it arrives unparsed.
 */
export function updateOrder(state: MockState, _ctx: Ctx, shopId: string, rawCode: string, raw: unknown): Order {
  const o = editableOrder(state, shopId, rawCode);
  const body = contractBody<OrderUpdateRequest>("order_update_request", raw);
  o.items = buildLines(state, shopId, body.items);
  o.order_value_vnd = orderTotal(o.items);
  return orderView(state, o);
}

/** Endpoint 31. */
export function deleteOrder(state: MockState, _ctx: Ctx, shopId: string, rawCode: string): void {
  const o = editableOrder(state, shopId, rawCode);
  state.orders.splice(state.orders.indexOf(o), 1);
}

/** Endpoint 12, newest first. */
export function listOrders(state: MockState, _ctx: Ctx, shopId: string): OrderList {
  const items = state.orders.filter((o) => o.shop_id === shopId).sort((a, b) => b.created_at.localeCompare(a.created_at));
  return { items: items.map((o) => orderView(state, o)) };
}
