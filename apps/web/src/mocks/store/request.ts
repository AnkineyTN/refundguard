import type { BuyerRequestCreate, BuyerRequestCreated, ComplaintGroup, WrongItemKind } from "@refundguard/contracts/types";
import { itemLabels } from "@/lib/items";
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
  if (new Set(ids).size !== ids.length) {
    throw new MockError(400, "validation_failed", "Mỗi món chỉ chọn một lần.", { fields: [{ field: "items", message_vi: "Có món bị chọn trùng." }] });
  }
  const labels = itemLabels(order.items);
  const lines = body.items.map((b) => {
    const n = order.items.findIndex((i) => i.item_id === b.item_id);
    // Step 2: not counted as a wrong lookup.
    if (n < 0) throw new MockError(422, "item_not_in_order", "Món bạn chọn không thuộc đơn này. Bạn tra lại mã đơn.");
    return { line: order.items[n]!, label: labels[n]!, complaint: b.complaint_text };
  });
  if (lines.some((l) => l.line.item_id in order.active_requests)) {
    throw new MockError(409, "request_exists", "Có món đã được gửi yêu cầu. Bạn chọn lại các món còn lại.");
  }
  const scenario = state.settings.scenario;
  const items: MockRequestItem[] = lines.map(({ line, label, complaint }) => {
    const { group, kind } = classifyMock(complaint, scenario);
    return {
      ...line,
      item_label: label,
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
  addLog(req, ctx, "buyer", "request_created", `Người mua gửi yêu cầu cho ${items.length} món.`);
  addLog(
    req,
    ctx,
    "agent",
    "request_classified",
    capture
      ? `AI xếp ${units.length} món vào nhóm cần chụp ảnh, ${items.length - units.length} món vào nhóm không chứng minh được bằng ảnh.`
      : "AI xếp mọi món vào nhóm không chứng minh được bằng ảnh.",
  );
  state.requests[requestId] = req;
  for (const i of items) order.active_requests[i.item_id] = requestId;
  const expires = ctx.now + LIMITS.captureWindowMs;
  if (capture) {
    state.sessions[requestId] = { request_id: requestId, dev, expires_at: expires, beats: buildBeats(units, ctx.rng) };
  }
  return { created: { capture_required: capture, capture_expires_at: capture ? iso(expires) : null }, requestId, dev };
}
