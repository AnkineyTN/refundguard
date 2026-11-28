import type { DefectType, SignalKey, StepKind, VerdictLabel } from "@refundguard/contracts/types";
import type { S } from "@/api/client";

/** AGENTS rule 8: AI only suggests. */
export const LABEL_VI: Record<VerdictLabel, string> = {
  accept: "Gợi ý chấp nhận",
  review: "Gợi ý xem kỹ",
  reject: "Gợi ý từ chối",
};

export const STATUS_VI: Record<S<"RequestStatus">, string> = {
  draft: "Mới tạo",
  capturing: "Đang chụp",
  analyzing: "Đang phân tích",
  analysis_failed: "Phân tích lỗi",
  awaiting_review: "Chờ duyệt",
  reshoot_requested: "Chờ chụp lại",
  accepted: "Đã chấp nhận",
  rejected: "Đã từ chối",
};

export const SIGNAL_VI: Record<SignalKey, string> = {
  step_compliance: "Làm đúng các nhịp",
  object_consistency: "Cùng một sản phẩm",
  reference_match: "Khớp ảnh chuẩn",
  claim_consistency: "Khớp lời khai",
  image_reuse: "Không dùng lại ảnh",
  capture_integrity: "Chụp trực tiếp",
};

export const STEP_KIND_VI: Record<StepKind, string> = {
  code_with_product: "Viết mã cạnh sản phẩm",
  fingers_with_product: "Giơ ngón tay cạnh sản phẩm",
  fingers_at_defect: "Giơ ngón tay cạnh chỗ lỗi",
  defect_closeup: "Cận cảnh chỗ lỗi",
  side_view: "Chụp một mặt sản phẩm",
  label_closeup: "Cận nhãn / tem",
  box_contents: "Đồ trong hộp",
  shipping_label: "Phiếu vận đơn",
};

export const DEFECT_VI: Record<DefectType, string> = {
  crack_broken: "Nứt / vỡ",
  scratch: "Trầy xước",
  stain: "Vết bẩn",
  tear: "Rách",
  deformed: "Móp / biến dạng",
  wrong_color_size: "Sai màu / size",
  missing_part: "Thiếu bộ phận",
  wrong_item: "Sai hàng",
  other: "Khác",
  none: "Không thấy lỗi",
};

export const OUTCOME_VI: Record<S<"SellerFrame">["outcome"], string> = {
  pass: "Đạt",
  fail: "Chưa đạt",
  unclear: "Chưa rõ",
  late: "Quá hạn",
};

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });
}
