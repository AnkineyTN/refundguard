import type { ComplaintGroup, ExtraBeatStatus, ImageSlot, LogAction, RequestItemView, RequestLabel, RequestStatus, SellerDecision, SignalKey, SignalStatus, SuggestedAction } from "@refundguard/contracts/types";

/** UI copy for contract enums (docs/plan.md §3.6). AI only suggests; the seller decides. */
export const LABEL_VI: Record<RequestLabel, string> = {
  trusted: "Đáng tin",
  need_more_evidence: "Cần thêm bằng chứng",
  suspected_fake: "Nghi giả",
  not_photo_verified: "Chưa xác thực bằng ảnh",
};

export const REQUEST_STATUS_VI: Record<RequestStatus, string> = {
  capturing: "Người mua đang chụp",
  assessing: "Đang thẩm định",
  awaiting_extra: "Chờ chụp bổ sung",
  ready: "Đã có kết luận",
  needs_human: "Cần người xem",
  capture_expired: "Hết hạn chụp",
  reopened: "Đã mở lại",
};

export const GROUP_VI: Record<ComplaintGroup, string> = {
  physical_damage: "Hỏng vật lý",
  wrong_item: "Sai mẫu, màu, cỡ",
  not_verifiable: "Không chứng minh bằng ảnh",
};

export const SIGNAL_VI: Record<SignalKey, string> = {
  challenge_compliance: "Đáp ứng thử thách",
  same_object: "Cùng một vật qua các nhịp",
  damage_consistency: "Vết hỏng nhất quán",
  reference_match: "Khớp ảnh gốc",
  claim_match: "Khớp lời khiếu nại",
  capture_integrity: "Toàn vẹn phiên chụp",
};

export const SIGNAL_STATUS_VI: Record<SignalStatus, string> = {
  pass: "Đạt",
  fail: "Không đạt",
  unclear: "Chưa rõ",
  not_applicable: "Không áp dụng",
};

export const ACTION_VI: Record<SuggestedAction, string> = {
  refund: "Đề xuất: hoàn tiền",
  request_more_evidence: "Đề xuất: yêu cầu chụp bổ sung",
  human_review: "Đề xuất: chuyển người xem kỹ",
};

export const DECISION_VI: Record<SellerDecision, string> = {
  refund: "Hoàn tiền",
  reject: "Từ chối",
  request_more_evidence: "Yêu cầu thêm bằng chứng",
};

const SLOT_BASE_VI = { overview: "Toàn cảnh", closeup: "Cận cảnh", rotate: "Đổi góc", extra: "Chụp thêm" } as const;

/** Caption of an evidence image slot: overview, closeup, rotate, reference_1..3. */
export function slotVi(slot: ImageSlot | string): string {
  if (slot in SLOT_BASE_VI) return SLOT_BASE_VI[slot as keyof typeof SLOT_BASE_VI];
  if (slot.startsWith("reference_")) return `Ảnh gốc ${slot.slice(-1)}`;
  return slot;
}

export const BEAT_ROLE_VI = { overview: "Toàn cảnh", closeup: "Cận cảnh", rotate: "Đổi góc", extra: "Chụp thêm" } as const;

/** (P1) State of the extra beat of one item, on the seller's item card. */
export const EXTRA_BEAT_STATUS_VI: Record<ExtraBeatStatus, string> = {
  pending: "Đang chờ",
  done: "Đã chụp",
  expired: "Hết hạn, người mua không chụp",
  cancelled: "Đã hủy vì bạn đã quyết định",
};

/** Same value as TRUSTED_MIN_SCORE in services/ai/app/assess/scoring.py: from this score up an item can be "Đáng tin". Keep the two in step. */
export const TRUSTED_MIN_SCORE = 80;

export const LABEL_REASON_CLAIM_UNCLEAR_VI = "Chưa xác nhận được lời khiếu nại qua ảnh, nên chưa thể đánh giá là đáng tin.";
export const LABEL_REASON_CLAIM_FAIL_VI = "Ảnh không khớp với lời khiếu nại.";
export const LABEL_REASON_REFERENCE_VI = "Chưa xác nhận được sản phẩm khác với ảnh gốc, nên chưa thể đánh giá là đáng tin.";

/**
 * Why an item scores TRUSTED_MIN_SCORE or more but is not labelled "Đáng tin" (the claim_match gate of decide_label in scoring.py).
 * Returns the first matching sentence, or null when there is nothing to add (hard rules and other failed signals already show on the card).
 */
export function labelReasonVi(item: RequestItemView): string | null {
  if (!item.label || item.label === "trusted") return null;
  if (item.trust_score == null || item.trust_score < TRUSTED_MIN_SCORE) return null;
  const signals = item.verdict?.signals;
  if (!signals) return null;
  const status = (key: SignalKey) => signals.find((s) => s.key === key)?.status;
  if (status("claim_match") === "unclear") return LABEL_REASON_CLAIM_UNCLEAR_VI;
  if (status("claim_match") === "fail") return LABEL_REASON_CLAIM_FAIL_VI;
  if (item.classification.group === "wrong_item" && status("reference_match") !== "pass") return LABEL_REASON_REFERENCE_VI;
  return null;
}

/** Fallback names of the log actions added for P1, when an entry has no detail_vi. */
export const LOG_ACTION_VI: Partial<Record<LogAction, string>> = {
  extra_beat_requested: "Mời chụp thêm",
  extra_beat_expired: "Hết hạn chụp thêm",
  extra_beat_cancelled: "Hủy chụp thêm",
  email_sent: "Đã gửi email",
  email_failed: "Chưa gửi được email",
};
