import type { ComplaintGroup, HardRuleCode, ImageSlot, RequestLabel, RequestStatus, SellerDecision, SignalKey, SignalStatus, SuggestedAction } from "@refundguard/contracts/types";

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

export const HARD_RULE_VI: Record<HardRuleCode, string> = {
  challenge_failed: "Trượt thử thách",
  virtual_camera: "Camera ảo",
  screen_detected: "Chụp lại màn hình",
  duplicate_unit: "Trùng đơn vị cùng sản phẩm",
};

const SLOT_BASE_VI = { overview: "Toàn cảnh", closeup: "Cận cảnh", rotate: "Đổi góc" } as const;

/** Caption of an evidence image slot: overview, closeup, rotate, reference_1..3, sibling_1..3. */
export function slotVi(slot: ImageSlot | string): string {
  if (slot in SLOT_BASE_VI) return SLOT_BASE_VI[slot as keyof typeof SLOT_BASE_VI];
  if (slot.startsWith("reference_")) return `Ảnh gốc ${slot.slice(-1)}`;
  if (slot.startsWith("sibling_")) return `Cận cảnh đơn vị cùng loại ${slot.slice(-1)}`;
  return slot;
}

export const BEAT_ROLE_VI = { overview: "Toàn cảnh", closeup: "Cận cảnh", rotate: "Đổi góc", extra: "Bổ sung" } as const;
