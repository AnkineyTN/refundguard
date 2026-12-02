import type { AssistantRequest, DecisionRequest, OrderCreateRequest, RequestLabel, RequestStatus, ProductCreateRequest, SellerLoginRequest, SellerRegisterRequest } from "@refundguard/contracts/types";
import { delay, http, HttpResponse } from "msw";
import { getSellerCookie, setSellerCookie } from "../jar";
import { getState, transact } from "../store";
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
  shopLink,
  suggestOrderCode,
  updateOrder,
  updateProduct,
} from "../store/seller";
import { answerAssistant, forcedAssistantError } from "../store/assistant";
import { decide, deleteFrames, listRequests, reopen, requestDetail } from "../store/inbox";
import { MockError } from "../store/state";
import { body, guard, latency, rawBody } from "./common";

export function sellerShop(): string {
  const c = getSellerCookie();
  if (!c) throw new MockError(401, "unauthenticated", "Phiên đăng nhập đã hết. Vui lòng đăng nhập lại.");
  return c.shop_id;
}

const json = (data: unknown, status = 200) => HttpResponse.json(data as object, { status });

/** Seller endpoints 1–12 and 28–31 (docs/contracts/api.md §5). The inbox endpoints 13–17 follow. */
export const sellerAccountHandlers = [
  http.post("*/api/seller/register", ({ request }) =>
    guard(async () => {
      const b = await body<SellerRegisterRequest>(request, "seller_register_request");
      await latency("api");
      const p = transact((s, c) => register(s, c, b));
      setSellerCookie({ shop_id: p.shop_id });
      return json(p, 201);
    }),
  ),
  http.post("*/api/seller/login", ({ request }) =>
    guard(async () => {
      const b = await body<SellerLoginRequest>(request, "seller_login_request");
      await latency("api");
      const p = transact((s, c) => login(s, c, b));
      setSellerCookie({ shop_id: p.shop_id });
      return json(p);
    }),
  ),
  http.post("*/api/seller/logout", () => {
    setSellerCookie(null);
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("*/api/seller/me", () => guard(() => json(transact((s, c) => me(s, c, sellerShop()))))),
  http.get("*/api/seller/shop-link", () => guard(() => json(transact((s, c) => shopLink(s, c, sellerShop()))))),
  http.post("*/api/seller/product-images", () => guard(() => json(transact((s, c) => productImageUpload(s, c, sellerShop())), 201))),
  http.post("*/api/seller/products", ({ request }) =>
    guard(async () => {
      const shop = sellerShop();
      const b = await body<ProductCreateRequest>(request, "product_create_request");
      await latency("api");
      return json(transact((s, c) => createProduct(s, c, shop, b)), 201);
    }),
  ),
  http.get("*/api/seller/products", () => guard(() => json(transact((s, c) => listProducts(s, c, sellerShop()))))),
  http.get("*/api/seller/order-code-suggestion", () => guard(() => json(transact((s, c) => suggestOrderCode(s, c, sellerShop()))))),
  http.post("*/api/seller/orders/trial", () => guard(() => json(transact((s, c) => createTrialOrder(s, c, sellerShop())), 201))),
  http.post("*/api/seller/orders", ({ request }) =>
    guard(async () => {
      const shop = sellerShop();
      const b = await body<OrderCreateRequest>(request, "order_create_request");
      await latency("api");
      return json(transact((s, c) => createOrder(s, c, shop, b)), 201);
    }),
  ),
  http.get("*/api/seller/orders", () => guard(() => json(transact((s, c) => listOrders(s, c, sellerShop()))))),
  // Endpoints 28–31. The body of 28 and 30 is checked after the 404 and 409 conditions, so the store validates it.
  http.patch("*/api/seller/products/:id", ({ params, request }) =>
    guard(async () => {
      const shop = sellerShop();
      const raw = await rawBody(request);
      await latency("api");
      return json(transact((s, c) => updateProduct(s, c, shop, String(params.id), raw)));
    }),
  ),
  http.delete("*/api/seller/products/:id", ({ params }) =>
    guard(() => {
      transact((s, c) => deleteProduct(s, c, sellerShop(), String(params.id)));
      return new HttpResponse(null, { status: 204 });
    }),
  ),
  http.put("*/api/seller/orders/:code", ({ params, request }) =>
    guard(async () => {
      const shop = sellerShop();
      const raw = await rawBody(request);
      await latency("api");
      return json(transact((s, c) => updateOrder(s, c, shop, String(params.code), raw)));
    }),
  ),
  http.delete("*/api/seller/orders/:code", ({ params }) =>
    guard(() => {
      transact((s, c) => deleteOrder(s, c, sellerShop(), String(params.code)));
      return new HttpResponse(null, { status: 204 });
    }),
  ),
];

/** Endpoints 13–17: the request inbox and the verdict page. */
export const sellerInboxHandlers = [
  http.get("*/api/seller/requests", ({ request }) =>
    guard(() => {
      const q = new URL(request.url).searchParams;
      const label = (q.get("label") || undefined) as RequestLabel | undefined;
      const status = (q.get("status") || undefined) as RequestStatus | undefined;
      const order_code = q.get("order_code") || undefined;
      return json(transact((s, c) => listRequests(s, c, sellerShop(), { label, status, order_code })));
    }),
  ),
  http.get("*/api/seller/requests/:id", ({ params }) => guard(() => json(transact((s, c) => requestDetail(s, c, sellerShop(), String(params.id)))))),
  http.post("*/api/seller/requests/:id/decision", ({ params, request }) =>
    guard(async () => {
      const shop = sellerShop();
      const b = await body<DecisionRequest>(request, "decision_request");
      return json(transact((s, c) => decide(s, c, shop, String(params.id), b)));
    }),
  ),
  http.post("*/api/seller/requests/:id/reopen", ({ params }) => guard(() => json(transact((s, c) => reopen(s, c, sellerShop(), String(params.id)))))),
  http.delete("*/api/seller/requests/:id/frames", ({ params }) =>
    guard(() => json(transact((s, c) => deleteFrames(s, c, sellerShop(), String(params.id))))),
  ),
  // Endpoint 32 (docs/contracts/api.md): the seller's assistant. Order of checks as the API: cookie, body, limits, answer.
  http.post("*/api/seller/assistant", ({ request }) =>
    guard(async () => {
      const shop = sellerShop();
      const b = await body<AssistantRequest>(request, "assistant_request");
      if (b.message.trim() === "") {
        throw new MockError(400, "validation_failed", "Dữ liệu gửi lên chưa hợp lệ. Bạn kiểm tra lại rồi thử lại.", {
          fields: [{ field: "message", message_vi: "Câu hỏi không được để trống." }],
        });
      }
      const outcome = getState().settings.assistantOutcome ?? "ok";
      if (outcome === "network") return HttpResponse.error();
      const forced = transact((_s, c) => forcedAssistantError(outcome, c));
      if (forced) throw forced;
      if (outcome === "slow" && import.meta.env.MODE !== "test") await delay(20_000);
      await latency("check");
      return json(transact((s, c) => answerAssistant(s, c, shop, b)));
    }),
  ),
];

export const sellerHandlers = [...sellerAccountHandlers, ...sellerInboxHandlers];
