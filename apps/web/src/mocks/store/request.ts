import type { BuyerRequestCreate, BuyerRequestCreated, ComplaintGroup, WrongItemKind } from "@refundguard/contracts/types";
import { buildBeats } from "./catalog";
import { findOrder } from "./lookup";
import { addLog, iso, LIMITS, MockError, newUlid, photoItems, randomToken, type Ctx, type MockRequest, type MockRequestItem, type MockState } from "./state";

/**
 * Mock stand-in for the Haiku classifier (docs/contracts/ai.md, mode classify). Keyword rules only, so demos are
 * predictable; the real API calls the AI package. A forced scenario wins.
 */
export function classifyMock(text: string, scenario: MockState["settings"]["scenario"]): { group: ComplaintGroup; kind: WrongItemKind | null } {
  if (scenario === "not_verifiable" || /thiếu|chậm|giao trễ|không nhận được/i.test(text)) return { group: "not_verifiable", kind: null };
  if (scenario === "wrong_item" || /sai màu|khác màu/i.test(text)) return { group: "wrong_item", kind: "color" };
  if (/sai cỡ|sai size|size/i.test(text)) return { group: "wrong_item", kind: "size" };
  if (/sai mẫu|giao nhầm/i.test(text)) return { group: "wrong_item", kind: "model" };
  return { group: "physical_damage", kind: null };
}

/** A rough damage location from the complaint, for the closeup sentence ("chỉ vào {damage_location_vi}"). */
function damageLocation(text: string): string | null {
  const m = /(?:ở|tại|chỗ)\s+([^,.;!?]{2,40})/i.exec(text);
  return m ? m[1]!.trim() : null;
}

export interface CreatedRequest {
  created: BuyerRequestCreated;
  requestId: string;
  /** Device id inside the tk_buyer cookie. */
  dev: string;
}

/** Endpoint 20 (api.md §6 "Gửi yêu cầu"): one request for 1–10 open lines of the order, one capture session. */
export function createRequest(state: MockState, ctx: Ctx, shopId: string, body: BuyerRequestCreate): CreatedRequest {
  const order = findOrder(state, ctx, shopId, body.order_code);
  const ids = body.items.map((i) => i.item_id);
  // Same sentences as the API (services/api/app/buyer_requests.py, errors.py, after S1).
  const repeated = ids.map((id, n) => ({ id, n })).filter(({ id, n }) => ids.indexOf(id) !== n);
  if (repeated.length > 0) {
    throw new MockError(400, "validation_failed", "Dữ liệu gửi lên chưa hợp lệ. Bạn kiểm tra lại rồi thử lại.", {
      fields: repeated.map(({ n }) => ({ field: `items.${n}.item_id`, message_vi: "Mỗi sản phẩm chỉ được chọn một lần." })),
    });
  }
  const lines = body.items.map((b) => {
    const line = order.items.find((i) => i.item_id === b.item_id);
    // Step 2: not counted as a wrong lookup.
    if (!line) throw new MockError(422, "item_not_in_order", "Có sản phẩm không thuộc đơn hàng này. Bạn tải lại trang rồi chọn lại.");
    return { line, complaint: b.complaint_text };
  });
  if (lines.some((l) => l.line.item_id in order.active_requests)) {
    throw new MockError(409, "request_exists", "Sản phẩm này đã gửi yêu cầu.");
  }
  const scenario = state.settings.scenario;
  const items: MockRequestItem[] = lines.map(({ line, complaint }) => {
    const { group, kind } = classifyMock(complaint, scenario);
    return {
      // quantity and line_value_vnd are copied from the order line at submit time.
      ...line,
      item_label: line.product_name,
      complaint_text: complaint,
      group,
      wrong_item_kind: kind,
      damage_location_vi: group === "physical_damage" ? damageLocation(complaint) : null,
      product_mismatch: false,
      label: group === "not_verifiable" ? "not_photo_verified" : null,
      trust_score: null,
      verdict: null,
      decision: null,
    };
  });
  const requestId = newUlid(ctx);
  const dev = randomToken(ctx, 16);
  const req: MockRequest = {
    request_id: requestId,
    shop_id: shopId,
    order_code: order.order_code,
    buyer: { full_name: body.buyer_name, email: body.buyer_email.toLowerCase() },
    created_at: iso(ctx.now),
    items,
    status: "capturing",
    frames_deleted: false,
    is_sample: false,
    scenario,
    assess_ready_at: null,
    log: [],
  };
  const units = photoItems(req);
  const capture = units.length > 0;
  if (!capture) req.status = "ready";
  addLog(req, ctx, "buyer", "request_created", `Người mua gửi yêu cầu cho ${items.length} sản phẩm.`);
  addLog(
    req,
    ctx,
    "agent",
    "request_classified",
    `Đã phân loại ${items.length} sản phẩm: ${units.length} sản phẩm cần chụp ảnh, ${items.length - units.length} sản phẩm chưa xác thực bằng ảnh.`,
  );
  state.requests[requestId] = req;
  for (const i of items) order.active_requests[i.item_id] = requestId;
  order.has_requests = true;
  const expires = ctx.now + LIMITS.captureWindowMs;
  if (capture) {
    state.sessions[requestId] = { request_id: requestId, dev, expires_at: expires, beats: buildBeats(units, ctx.rng) };
  }
  return { created: { capture_required: capture, capture_expires_at: capture ? iso(expires) : null }, requestId, dev };
}
