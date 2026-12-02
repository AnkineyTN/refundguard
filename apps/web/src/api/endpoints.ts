import type * as C from "@refundguard/contracts/types";

/** Every HTTP endpoint of docs/contracts/api.md (numbers in comments), with its contract types. */
export type ApiGroup = "system" | "seller" | "buyer";
type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

interface Spec<M extends Method, Req, Res, Q = never> {
  method: M;
  path: string;
  group: ApiGroup;
  /** Contract def that validates the 2xx body (null for 204). */
  res: string | null;
  readonly _types?: { req: Req; res: Res; query: Q };
}

function ep<Req = never, Res = void, Q = never>(method: Method, path: string, res: string | null): Spec<Method, Req, Res, Q> {
  const group: ApiGroup = path.startsWith("/api/seller") ? "seller" : path.startsWith("/api/buyer") ? "buyer" : "system";
  return { method, path, group, res };
}

export const ENDPOINTS = {
  "system.health": ep<never, C.Health>("GET", "/api/health", "health"), // 0
  "seller.register": ep<C.SellerRegisterRequest, C.SellerProfile>("POST", "/api/seller/register", "seller_profile"), // 1
  "seller.login": ep<C.SellerLoginRequest, C.SellerProfile>("POST", "/api/seller/login", "seller_profile"), // 2
  "seller.logout": ep("POST", "/api/seller/logout", null), // 3
  "seller.me": ep<never, C.SellerProfile>("GET", "/api/seller/me", "seller_profile"), // 4
  "seller.shopLink": ep<never, C.ShopLink>("GET", "/api/seller/shop-link", "shop_link"), // 5
  "seller.productImageUpload": ep<never, C.ProductImageUpload>("POST", "/api/seller/product-images", "product_image_upload"), // 6
  "seller.createProduct": ep<C.ProductCreateRequest, C.Product>("POST", "/api/seller/products", "product"), // 7
  "seller.products": ep<never, C.ProductList>("GET", "/api/seller/products", "product_list"), // 8
  "seller.orderCodeSuggestion": ep<never, C.OrderCodeSuggestion>("GET", "/api/seller/order-code-suggestion", "order_code_suggestion"), // 9
  "seller.createOrder": ep<C.OrderCreateRequest, C.Order>("POST", "/api/seller/orders", "order"), // 10
  "seller.createTrialOrder": ep<never, C.Order>("POST", "/api/seller/orders/trial", "order"), // 11
  "seller.orders": ep<never, C.OrderList>("GET", "/api/seller/orders", "order_list"), // 12
  "seller.requests": ep<never, C.RequestList, { label?: C.RequestLabel; status?: C.RequestStatus; order_code?: C.OrderCode }>(
    "GET",
    "/api/seller/requests",
    "request_list",
  ), // 13
  "seller.request": ep<never, C.RequestDetail>("GET", "/api/seller/requests/{request_id}", "request_detail"), // 14
  "seller.decide": ep<C.DecisionRequest, C.RequestDetail>("POST", "/api/seller/requests/{request_id}/decision", "request_detail"), // 15
  "seller.reopen": ep<never, C.RequestDetail>("POST", "/api/seller/requests/{request_id}/reopen", "request_detail"), // 16
  "seller.deleteFrames": ep<never, C.RequestDetail>("DELETE", "/api/seller/requests/{request_id}/frames", "request_detail"), // 17
  "seller.updateProduct": ep<C.ProductUpdateRequest, C.Product>("PATCH", "/api/seller/products/{product_id}", "product"), // 28
  "seller.deleteProduct": ep("DELETE", "/api/seller/products/{product_id}", null), // 29
  "seller.updateOrder": ep<C.OrderUpdateRequest, C.Order>("PUT", "/api/seller/orders/{order_code}", "order"), // 30
  "seller.deleteOrder": ep("DELETE", "/api/seller/orders/{order_code}", null), // 31
  "seller.assistant": ep<C.AssistantRequest, C.AssistantReply>("POST", "/api/seller/assistant", "assistant_reply"), // 32
  "buyer.shop": ep<never, C.ShopPublic>("GET", "/api/buyer/shops/{shop_id}", "shop_public"), // 18
  "buyer.orderLookup": ep<C.OrderLookupRequest, C.OrderLookupResult>("POST", "/api/buyer/shops/{shop_id}/order-lookup", "order_lookup_result"), // 19
  "buyer.createRequest": ep<C.BuyerRequestCreate, C.BuyerRequestCreated>("POST", "/api/buyer/shops/{shop_id}/requests", "buyer_request_created"), // 20
  "buyer.session": ep<never, C.BuyerSession>("GET", "/api/buyer/session", "buyer_session"), // 21
  "buyer.createHandoff": ep<never, C.HandoffCreated>("POST", "/api/buyer/session/handoff", "handoff_created"), // 22
  "buyer.redeemHandoff": ep<C.HandoffRedeemRequest, C.BuyerSession>("POST", "/api/buyer/handoff/redeem", "buyer_session"), // 23
  "buyer.nextBeat": ep<C.NextBeatRequest, C.BeatView>("POST", "/api/buyer/session/beats/next", "beat_view"), // 24
  "buyer.uploadUrls": ep<never, C.BeatUploadUrls>("POST", "/api/buyer/session/beats/{index}/upload-urls", "beat_upload_urls"), // 25
  "buyer.completeBeat": ep<C.BeatCompleteRequest, C.BeatCompleteResult>("POST", "/api/buyer/session/beats/{index}/complete", "beat_complete_result"), // 26
  "buyer.deleteFrames": ep("DELETE", "/api/buyer/session/frames", null), // 27
} as const;

export type EndpointId = keyof typeof ENDPOINTS;
type Types<Id extends EndpointId> = NonNullable<(typeof ENDPOINTS)[Id]["_types"]>;
export type ReqOf<Id extends EndpointId> = Types<Id>["req"];
export type ResOf<Id extends EndpointId> = Types<Id>["res"];
export type QueryOf<Id extends EndpointId> = Types<Id>["query"];

/** Fills `{name}` segments; throws when a param is missing. */
export function fillPath(template: string, params: Record<string, string | number> = {}): string {
  return template.replace(/\{(\w+)\}/g, (_, name: string) => {
    const v = params[name];
    if (v === undefined) throw new Error(`missing path param ${name} for ${template}`);
    return encodeURIComponent(String(v));
  });
}
