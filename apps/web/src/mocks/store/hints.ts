import type { HintCode } from "@refundguard/contracts/types";

/** docs/05 §3.3 — fixed copy per hint code. */
export const HINT_VI: Record<HintCode, string> = {
  blurry: "Ảnh bị mờ. Giữ chắc tay và chụp lại.",
  dark: "Ảnh tối quá. Ra chỗ sáng hơn rồi chụp lại.",
  too_far: "Sản phẩm ở xa quá. Đưa máy lại gần hơn.",
  obstructed: "Có vật che khuất. Dọn khung hình rồi chụp lại.",
  product_not_visible: "Chưa thấy sản phẩm trong ảnh.",
  paper_not_visible: "Chưa thấy tờ giấy ghi mã.",
  code_unreadable: "Chưa đọc được mã. Viết to, đậm và đưa giấy gần camera hơn.",
  code_mismatch: "Mã trên giấy chưa đúng. Kiểm tra lại mã mới trên màn hình.",
  hand_not_visible: "Chưa thấy bàn tay trong ảnh.",
  finger_count_mismatch: "Số ngón tay chưa đúng yêu cầu.",
  not_near_defect: "Đặt tay sát chỗ bị lỗi hơn.",
  defect_not_visible: "Chưa thấy chỗ lỗi. Chụp gần và rõ vị trí lỗi.",
  wrong_side: "Chưa đúng mặt yêu cầu. Xoay sản phẩm theo hướng dẫn.",
  label_not_visible: "Chưa thấy nhãn/tem. Chụp gần hơn.",
  box_not_open: "Hãy mở hộp và bày các món bên trong ra.",
  screen_detected: "Hãy chụp sản phẩm thật, không chụp lại ảnh trên màn hình hay ảnh in.",
  service_busy: "Hệ thống đang bận. Vui lòng chụp lại (không tính lượt).",
};

export const LATE_HINT_VI = "Đã quá thời gian cho nhịp này. Bạn sẽ nhận hướng dẫn mới.";
