import type {
  CaptureBeatView,
  DecisionRequest,
  EvidenceImageView,
  RequestDetail,
  RequestItemView,
  RequestLabel,
  RequestList,
  RequestStatus,
  RequestSummary,
  SellerDecision,
  Verdict,
} from "@refundguard/contracts/types";
import { composeDecisionEmail, EMAIL_ERROR_VI, type DecidedLine } from "./decisionEmail";
import { normalizeOrderCode } from "./lookup";
import { endExtraPhase } from "./session";
import {
  absUrl,
  addLog,
  findShop,
  iso,
  MockError,
  requestLabel,
  requestScore,
  type Ctx,
  type MockRequest,
  type MockRequestItem,
  type MockState,
} from "./state";

/** The decision names of the API's log lines (services/api/app/inbox.py `_DECISION_VI`). */
const DECISION_LOG_VI: Record<SellerDecision, string> = {
  refund: "Hoàn tiền",
  reject: "Từ chối",
  request_more_evidence: "Xin thêm bằng chứng",
};

const mediaUrl = (ctx: Ctx, key: string) => absUrl(ctx, `/__mock-s3/${encodeURIComponent(key)}`);

/** Frames the mock never stored (seeded samples) fall back to placeholder art. */
function frameUrl(state: MockState, ctx: Ctx, key: string, i: number): string {
  return key in state.uploads ? mediaUrl(ctx, key) : absUrl(ctx, `/mock-assets/frame-${i % 4}.svg`);
}

/** docs/contracts/api.md §5 (13): rank by status or label, then lower trust_score, then newer. */
const RANK: Record<string, number> = {
  needs_human: 0,
  suspected_fake: 1,
  need_more_evidence: 2,
  not_photo_verified: 3,
  trusted: 4,
  assessing: 5,
  awaiting_extra: 6,
  capturing: 7,
  capture_expired: 8,
  reopened: 9,
};

function rankOf(r: MockRequest): number {
  const label = requestLabel(r);
  if (r.status === "ready" && label) return RANK[label]!;
  return RANK[r.status] ?? 10;
}

function summary(r: MockRequest): RequestSummary {
  return {
    request_id: r.request_id,
    created_at: r.created_at,
    order_code: r.order_code,
    items: r.items.map((i) => ({
      item_id: i.item_id,
      product_id: i.product_id,
      product_name: i.product_name,
      price_vnd: i.price_vnd,
      quantity: i.quantity,
      line_value_vnd: i.line_value_vnd,
      group: i.group,
      label: i.label,
      trust_score: i.trust_score,
      decision: i.decision?.decision ?? null,
    })),
    status: r.status,
    label: requestLabel(r),
    trust_score: requestScore(r),
    product_mismatch: r.items.some((i) => i.product_mismatch),
    is_sample: r.is_sample,
  };
}

/**
 * Endpoint 13. Without `label`: every request with at least one item of group (a) or (b). With `label`: requests
 * with at least one item of that label (not_photo_verified is the "Chưa xác thực bằng ảnh" tab). With `order_code`
 * (normalized like an order code): only the requests of that order, newest first, not ranked by risk; an unknown
 * order is an empty list, and group (c) requests are included because the order tab shows every submission.
 */
export function listRequests(
  state: MockState,
  _ctx: Ctx,
  shopId: string,
  q: { label?: RequestLabel; status?: RequestStatus; order_code?: string },
): RequestList {
  findShop(state, shopId);
  const orderCode = q.order_code ? normalizeOrderCode(q.order_code) : undefined;
  const items = Object.values(state.requests)
    .filter((r) => r.shop_id === shopId)
    .filter((r) => (orderCode ? r.order_code === orderCode : true))
    .filter((r) => (q.label ? r.items.some((i) => i.label === q.label) : orderCode || r.items.some((i) => i.group !== "not_verifiable")))
    .filter((r) => !q.status || r.status === q.status)
    .sort((a, b) =>
      orderCode
        ? b.created_at.localeCompare(a.created_at)
        : rankOf(a) - rankOf(b) || (requestScore(a) ?? 101) - (requestScore(b) ?? 101) || b.created_at.localeCompare(a.created_at),
    )
    .slice(0, 500);
  return { items: items.map(summary) };
}

function own(state: MockState, shopId: string, requestId: string): MockRequest {
  findShop(state, shopId);
  const r = state.requests[requestId];
  if (!r || r.shop_id !== shopId) throw new MockError(404, "not_found", "Không tìm thấy yêu cầu.");
  return r;
}

/** (C2g) The API ends the "request more evidence" draft with ` Link: {shop link}` when it answers; the stored verdict is unchanged. */
function withShopLink(verdict: Verdict, shopUrl: string): Verdict {
  const text = verdict.reply_drafts.request_more_evidence;
  if (text.includes("Link: ")) return verdict;
  return { ...verdict, reply_drafts: { ...verdict.reply_drafts, request_more_evidence: `${text} Link: ${shopUrl}` } };
}

function itemView(state: MockState, ctx: Ctx, r: MockRequest, i: MockRequestItem): RequestItemView {
  const product = state.products.find((p) => p.product_id === i.product_id);
  const images = product?.images ?? [];
  const evidence: EvidenceImageView[] = (i.verdict?.evidence_images ?? [])
    .filter((e) => !(r.frames_deleted && !e.slot.startsWith("reference")))
    .map((e, n) => {
      if (e.slot.startsWith("reference")) {
        const img = images[Number(e.slot.slice(-1)) - 1];
        return { slot: e.slot, url: absUrl(ctx, img?.path ?? "/mock-assets/frame-missing.svg") };
      }
      return { slot: e.slot, url: frameUrl(state, ctx, e.s3_key, n) };
    });
  return {
    item_id: i.item_id,
    product_id: i.product_id,
    product_name: i.product_name,
    price_vnd: i.price_vnd,
    quantity: i.quantity,
    line_value_vnd: i.line_value_vnd,
    reference_images: images.map((img) => ({ image_id: img.image_id, url: absUrl(ctx, img.path) })),
    complaint_text: i.complaint_text,
    classification: {
      item_id: i.item_id,
      group: i.group,
      wrong_item_kind: i.wrong_item_kind,
      damage_location_vi: i.damage_location_vi,
      product_mismatch: i.product_mismatch,
      product_mismatch_note_vi: null,
    },
    verdict: i.verdict ? withShopLink(i.verdict, absUrl(ctx, `/s/${r.shop_id}`)) : null,
    label: i.label,
    trust_score: i.trust_score,
    evidence_images: evidence,
    decision: i.decision,
    ...(i.extra !== undefined ? { extra_beat: i.extra } : {}),
  };
}

/** Endpoint 14. Image URLs are regenerated on every call, like presigned GETs. */
export function requestDetail(state: MockState, ctx: Ctx, shopId: string, requestId: string): RequestDetail {
  const r = own(state, shopId, requestId);
  const order = state.orders.find((o) => o.shop_id === shopId && o.order_code === r.order_code);
  const session = state.sessions[requestId];
  const capture: CaptureBeatView[] = (session?.beats ?? []).map((b) => ({
    index: b.index,
    role: b.role,
    template_id: b.template_id,
    item_ids: b.item_ids,
    status: b.status,
    attempts: b.attempts.map((a) => ({
      attempt: a.attempt,
      instruction_vi: a.instruction_vi,
      outcome: a.outcome,
      hint_vi: a.hint_vi,
      frames: r.frames_deleted ? [] : a.frame_keys.map((k, i) => ({ frame_index: i, url: frameUrl(state, ctx, k, i) })),
      issued_at: iso(a.issued_at),
      completed_at: a.completed_at === null ? null : iso(a.completed_at),
    })),
  }));
  return {
    request_id: r.request_id,
    created_at: r.created_at,
    status: r.status,
    label: requestLabel(r),
    trust_score: requestScore(r),
    is_sample: r.is_sample,
    order: { order_code: r.order_code, order_value_vnd: order?.order_value_vnd ?? r.items.reduce((s, i) => s + i.line_value_vnd, 0) },
    buyer: { full_name: r.buyer.full_name, email: r.buyer.email },
    classification_source: "model",
    items: r.items.map((i) => itemView(state, ctx, r, i)),
    capture,
    frames_deleted: r.frames_deleted,
    log: r.log,
    emails: r.emails ?? [],
    ...(r.extra_deadline_at !== undefined ? { extra_deadline_at: r.extra_deadline_at === null ? null : iso(r.extra_deadline_at) } : {}),
  };
}

/**
 * Endpoint 15: decisions for one or more items; items not listed keep theirs. Needs a verdict (ready),
 * needs_human, awaiting_extra, or capture_expired with a verdict (F1). A repeated or unknown item_id is 400 validation_failed.
 */
export function decide(state: MockState, ctx: Ctx, shopId: string, requestId: string, body: DecisionRequest): RequestDetail {
  const r = own(state, shopId, requestId);
  // (F1) A capture that ran out after the verdict still has a conclusion to decide on (same rule as `_plain_decidable` of the API).
  const expiredWithVerdict = r.status === "capture_expired" && r.items.some((i) => i.verdict !== null);
  if (r.status !== "ready" && r.status !== "needs_human" && r.status !== "awaiting_extra" && !expiredWithVerdict) throw new MockError(409, "invalid_state", "Yêu cầu chưa có kết luận để quyết định.");
  const ids = body.items.map((d) => d.item_id);
  const bad = body.items.findIndex((d, n) => ids.indexOf(d.item_id) !== n || !r.items.some((i) => i.item_id === d.item_id));
  if (bad >= 0) {
    const repeated = ids.indexOf(body.items[bad]!.item_id) !== bad;
    throw new MockError(400, "validation_failed", "Dữ liệu gửi lên chưa hợp lệ. Bạn kiểm tra lại rồi thử lại.", {
      fields: [{ field: `items.${bad}.item_id`, message_vi: repeated ? "Sản phẩm này bị lặp lại." : "Sản phẩm này không thuộc yêu cầu." }],
    });
  }
  // (P1) Deciding while awaiting_extra ends the extra phase first (exit (c) of data.md): pending lines are cancelled.
  if (r.status === "awaiting_extra") endExtraPhase(state, ctx, r, "cancelled");
  // "đã cập nhật" subject when a line of this round already had a decision (read before writing, as the API does).
  const updated = body.items.some((d) => r.items.find((i) => i.item_id === d.item_id)!.decision !== null);
  const order = state.orders.find((o) => o.shop_id === shopId && o.order_code === r.order_code);
  for (const d of body.items) {
    const item = r.items.find((i) => i.item_id === d.item_id)!;
    item.decision = { decision: d.decision, note: d.note, decided_at: iso(ctx.now) };
    // (C2h) "Yêu cầu thêm bằng chứng" frees only this line, and only if this request still holds its lock: the buyer sends
    // a new request for it with the same order code. The request keeps its status. Later decisions never lock it again.
    const opened = d.decision === "request_more_evidence" && order?.active_requests[item.item_id] === requestId;
    if (opened) delete order!.active_requests[item.item_id];
    addLog(
      r,
      ctx,
      "seller",
      "decision_recorded",
      `Người bán chọn ${DECISION_LOG_VI[d.decision]} cho ${item.product_name}.${opened ? " Sản phẩm được mở lại để người mua gửi yêu cầu mới." : ""}`,
    );
  }
  recordDecisionEmail(state, ctx, r, body, updated);
  return requestDetail(state, ctx, shopId, requestId);
}

/**
 * (E1) One email per call of endpoint 15, saved with the decision as a DecisionEmailView (api.md "Email quyết định
 * cho người mua"). The mock never sends anything: the dev panel picks the outcome (sent by default).
 */
function recordDecisionEmail(state: MockState, ctx: Ctx, r: MockRequest, body: DecisionRequest, updated: boolean): void {
  const shopName = state.shops.find((s) => s.shop_id === r.shop_id)?.shop_name ?? "Shop";
  const decided = new Map(body.items.map((d) => [d.item_id, d.decision]));
  // In the order of the request's lines (i1, i2, … as the API sorts by item_id).
  const lines: (DecidedLine & { item_id: string })[] = r.items
    .filter((i) => decided.has(i.item_id))
    .map((i) => ({ item_id: i.item_id, product_name: i.product_name, quantity: i.quantity, line_value_vnd: i.line_value_vnd, decision: decided.get(i.item_id)! }));
  const [subject, body_text] = composeDecisionEmail(shopName, absUrl(ctx, `/s/${r.shop_id}`), lines, updated);
  const round = (r.decision_rounds ?? 0) + 1;
  r.decision_rounds = round;
  const status = state.settings.emailOutcome ?? "sent";
  (r.emails ??= []).push({
    email_id: `${r.request_id}-${round}`,
    created_at: iso(ctx.now),
    item_ids: lines.map((l) => l.item_id),
    status,
    error_vi: EMAIL_ERROR_VI[status],
    subject,
    body_text,
    sent_at: status === "sent" ? iso(ctx.now) : null,
  });
  if (r.emails.length > 20) r.emails.splice(0, r.emails.length - 20);
  if (status === "sent") addLog(r, ctx, "system", "email_sent", `Đã gửi email quyết định cho ${lines.length} sản phẩm.`);
  if (status === "failed") addLog(r, ctx, "system", "email_failed", `Chưa gửi được email quyết định cho ${lines.length} sản phẩm.`);
}

/** Endpoint 16: frees every line of the request so the buyer can send a new request for them. */
export function reopen(state: MockState, ctx: Ctx, shopId: string, requestId: string): RequestDetail {
  const r = own(state, shopId, requestId);
  if (r.status === "reopened") throw new MockError(409, "invalid_state", "Yêu cầu này đã được mở lại.");
  if (r.status === "awaiting_extra") endExtraPhase(state, ctx, r, "cancelled");
  r.status = "reopened";
  const order = state.orders.find((o) => o.shop_id === shopId && o.order_code === r.order_code);
  let freed = 0;
  for (const i of r.items) {
    if (order && order.active_requests[i.item_id] === requestId) {
      delete order.active_requests[i.item_id];
      freed++;
    }
  }
  addLog(r, ctx, "seller", "request_reopened", `Người bán mở lại yêu cầu cho ${freed} sản phẩm của đơn ${r.order_code}.`);
  return requestDetail(state, ctx, shopId, requestId);
}

/** Endpoint 17. */
export function deleteFrames(state: MockState, ctx: Ctx, shopId: string, requestId: string): RequestDetail {
  const r = own(state, shopId, requestId);
  for (const k of Object.keys(state.uploads)) if (k.includes(`/${requestId}/`)) delete state.uploads[k];
  if (!r.frames_deleted) addLog(r, ctx, "seller", "frames_deleted", "Người bán xoá khung hình của yêu cầu.");
  r.frames_deleted = true;
  return requestDetail(state, ctx, shopId, requestId);
}
