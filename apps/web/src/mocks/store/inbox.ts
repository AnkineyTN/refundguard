import type {
  CaptureBeatView,
  DecisionRequest,
  EvidenceImageView,
  RequestDetail,
  RequestLabel,
  RequestList,
  RequestStatus,
  RequestSummary,
} from "@refundguard/contracts/types";
import { absUrl, addLog, findShop, iso, MockError, type Ctx, type MockRequest, type MockState } from "./state";

const mediaUrl = (ctx: Ctx, key: string) => absUrl(ctx, `/__mock-s3/${encodeURIComponent(key)}`);

/** Frames the mock never stored (seeded samples) fall back to placeholder art. */
function frameUrl(state: MockState, ctx: Ctx, key: string, i: number): string {
  return key in state.uploads ? mediaUrl(ctx, key) : absUrl(ctx, `/mock-assets/frame-${i % 4}.svg`);
}

/** docs/contracts/api.md §5 (13): rank by status/label, then lower trust_score, then newer. */
const RANK: Record<string, number> = {
  needs_human: 0,
  suspected_fake: 1,
  need_more_evidence: 2,
  trusted: 3,
  assessing: 4,
  capturing: 5,
  capture_expired: 6,
  reopened: 7,
};

function rankOf(r: MockRequest): number {
  if (r.status === "ready" && r.label && r.label in RANK) return RANK[r.label]!;
  if (r.status === "ready") return 3;
  return RANK[r.status] ?? 8;
}

function summary(r: MockRequest): RequestSummary {
  return {
    request_id: r.request_id,
    created_at: r.created_at,
    order_code: r.order_code,
    product_name: r.product_name,
    group: r.group,
    status: r.status,
    label: r.label,
    trust_score: r.trust_score,
    product_mismatch: false,
    decision: r.decision?.decision ?? null,
    is_sample: r.is_sample,
  };
}

/** Endpoint 13. Without `label`, the not_photo_verified group (c) is left out (its own tab). */
export function listRequests(state: MockState, _ctx: Ctx, shopId: string, q: { label?: RequestLabel; status?: RequestStatus }): RequestList {
  findShop(state, shopId);
  const items = Object.values(state.requests)
    .filter((r) => r.shop_id === shopId)
    .filter((r) => (q.label ? r.label === q.label : r.label !== "not_photo_verified"))
    .filter((r) => !q.status || r.status === q.status)
    .sort((a, b) => rankOf(a) - rankOf(b) || (a.trust_score ?? 101) - (b.trust_score ?? 101) || b.created_at.localeCompare(a.created_at))
    .slice(0, 500);
  return { items: items.map(summary) };
}

function own(state: MockState, shopId: string, requestId: string): MockRequest {
  findShop(state, shopId);
  const r = state.requests[requestId];
  if (!r || r.shop_id !== shopId) throw new MockError(404, "not_found", "Không tìm thấy yêu cầu.");
  return r;
}

/** Endpoint 14. Image URLs are regenerated on every call, like presigned GETs. */
export function requestDetail(state: MockState, ctx: Ctx, shopId: string, requestId: string): RequestDetail {
  const r = own(state, shopId, requestId);
  const order = state.orders.find((o) => o.shop_id === shopId && o.order_code === r.order_code);
  const product = state.products.find((p) => p.product_id === r.product_id);
  const session = state.sessions[requestId];
  const capture: CaptureBeatView[] = (session?.beats ?? []).map((b) => ({
    index: b.index,
    template_id: b.template_id,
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
  const evidence: EvidenceImageView[] = (r.verdict?.evidence_images ?? [])
    .filter((e) => !(r.frames_deleted && e.slot.startsWith("beat")))
    .map((e, i) => {
      if (e.slot.startsWith("reference")) {
        const img = product?.images[Number(e.slot.slice(-1)) - 1];
        return { slot: e.slot, url: absUrl(ctx, img?.path ?? `/mock-assets/frame-missing.svg`) };
      }
      return { slot: e.slot, url: frameUrl(state, ctx, e.s3_key, i) };
    });
  return {
    request_id: r.request_id,
    created_at: r.created_at,
    status: r.status,
    label: r.label,
    trust_score: r.trust_score,
    is_sample: r.is_sample,
    order: { order_code: r.order_code, order_value_vnd: order?.order_value_vnd ?? null },
    product: {
      product_id: r.product_id,
      name: r.product_name,
      images: (product?.images ?? []).map((i) => ({ image_id: i.image_id, url: absUrl(ctx, i.path) })),
    },
    buyer: { full_name: r.buyer.full_name, phone: r.buyer.phone },
    complaint_text: r.complaint_text,
    classification: {
      group: r.group,
      wrong_item_kind: r.wrong_item_kind,
      damage_location_vi: r.damage_location_vi,
      product_mismatch: false,
      product_mismatch_note_vi: null,
      source: "model",
    },
    capture,
    verdict: r.verdict,
    evidence_images: evidence,
    decision: r.decision,
    frames_deleted: r.frames_deleted,
    log: r.log,
  };
}

/** Endpoint 15: needs a verdict (ready) or needs_human; overwrites and logs every time. */
export function decide(state: MockState, ctx: Ctx, shopId: string, requestId: string, body: DecisionRequest): RequestDetail {
  const r = own(state, shopId, requestId);
  if (r.status !== "ready" && r.status !== "needs_human") throw new MockError(409, "invalid_state", "Yêu cầu chưa có kết luận để quyết định.");
  r.decision = { decision: body.decision, note: body.note, decided_at: iso(ctx.now) };
  addLog(r, ctx, "seller", "decision_recorded", `Người bán quyết định: ${body.decision}.`);
  return requestDetail(state, ctx, shopId, requestId);
}

/** Endpoint 16: frees that product of the order so the buyer can send a new request. */
export function reopen(state: MockState, ctx: Ctx, shopId: string, requestId: string): RequestDetail {
  const r = own(state, shopId, requestId);
  if (r.status === "reopened") throw new MockError(409, "invalid_state", "Yêu cầu này đã được mở lại.");
  r.status = "reopened";
  const order = state.orders.find((o) => o.shop_id === shopId && o.order_code === r.order_code);
  if (order && order.active_requests[r.product_id] === requestId) delete order.active_requests[r.product_id];
  addLog(r, ctx, "seller", "request_reopened", "Người bán mở lại yêu cầu; người mua gửi lại được cho món này.");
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
