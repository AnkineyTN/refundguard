import type { BuyerRequestCreate, BuyerRequestCreated, ComplaintGroup, WrongItemKind } from "@refundguard/contracts/types";
import { templateFor } from "./catalog";
import { findOrder } from "./lookup";
import { addLog, iso, LIMITS, MockError, newUlid, randomToken, type Ctx, type MockRequest, type MockState } from "./state";

/**
 * Mock stand-in for the Haiku classifier (docs/contracts/ai.md §classify). Keyword rules only, so demos are
 * predictable; the real API calls the AI package. A forced scenario wins.
 */
export function classifyMock(text: string, scenario: MockState["settings"]["scenario"]): { group: ComplaintGroup; kind: WrongItemKind | null } {
  if (scenario === "not_verifiable" || /thiếu|chậm|giao trễ|không nhận được/i.test(text)) return { group: "not_verifiable", kind: null };
  if (scenario === "wrong_item" || /sai màu|khác màu/i.test(text)) return { group: "wrong_item", kind: "color" };
  if (/sai cỡ|sai size|size/i.test(text)) return { group: "wrong_item", kind: "size" };
  if (/sai mẫu|giao nhầm/i.test(text)) return { group: "wrong_item", kind: "model" };
  return { group: "physical_damage", kind: null };
}

export interface CreatedRequest {
  created: BuyerRequestCreated;
  requestId: string;
  /** Device id inside the tk_buyer cookie. */
  dev: string;
}

/** Endpoint 20. One active request per (order, product). */
export function createRequest(state: MockState, ctx: Ctx, shopId: string, body: BuyerRequestCreate): CreatedRequest {
  const order = findOrder(state, ctx, shopId, body.order_code);
  const item = order.items.find((i) => i.product_id === body.product_id);
  if (!item) {
    // api.md §6 "Gửi yêu cầu (20)" step 2: not counted as a wrong lookup.
    throw new MockError(422, "product_not_in_order", "Món bạn chọn không thuộc đơn này. Bạn chọn lại món trong đơn.");
  }
  if (item.product_id in order.active_requests) {
    throw new MockError(409, "request_exists", "Món này đã được gửi yêu cầu.");
  }
  const scenario = state.settings.scenario;
  const { group, kind } = classifyMock(body.complaint_text, scenario);
  const requestId = newUlid(ctx);
  const dev = randomToken(ctx, 16);
  const capture = group !== "not_verifiable";
  const req: MockRequest = {
    request_id: requestId,
    shop_id: shopId,
    order_code: order.order_code,
    product_id: item.product_id,
    product_name: item.product_name,
    buyer: { full_name: body.buyer_name, phone: body.buyer_phone },
    complaint_text: body.complaint_text,
    created_at: iso(ctx.now),
    group,
    wrong_item_kind: kind,
    damage_location_vi: group === "physical_damage" ? "chỗ hỏng" : null,
    status: capture ? "capturing" : "ready",
    label: capture ? null : "not_photo_verified",
    trust_score: null,
    verdict: null,
    decision: null,
    frames_deleted: false,
    is_sample: false,
    scenario,
    assess_ready_at: null,
    log: [],
  };
  addLog(req, ctx, "buyer", "request_created", "Người mua gửi yêu cầu.");
  addLog(req, ctx, "agent", "request_classified", capture ? "AI xếp khiếu nại vào nhóm cần chụp ảnh." : "AI xếp khiếu nại vào nhóm không chứng minh được bằng ảnh.");
  state.requests[requestId] = req;
  order.active_requests[item.product_id] = requestId;
  const expires = ctx.now + LIMITS.captureWindowMs;
  if (capture) {
    state.sessions[requestId] = {
      request_id: requestId,
      dev,
      expires_at: expires,
      beats: [1, 2, 3].map((index) => ({ index, template_id: templateFor(index), status: "pending", attempts: [], retry: null, busy_used: false })),
    };
  }
  return { created: { capture_required: capture, capture_expires_at: capture ? iso(expires) : null }, requestId, dev };
}
