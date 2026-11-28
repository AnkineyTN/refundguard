import type { S } from "@/api/client";

/** Mock-only list for /demo; `key` matches `?scenario=`. */
export const DEMO_SCENARIOS: S<"DemoScenario">[] = [
  { key: "all_pass", titleVi: "Hồ sơ hợp lệ", stepsVi: ["Tạo hồ sơ DEMO-001, lý do Hàng lỗi", "Chụp đủ 4 nhịp", "Người bán thấy Gợi ý chấp nhận"] },
  { key: "wrong_code_twice", titleVi: "Viết sai mã hai lần", stepsVi: ["Ở nhịp 0 viết sai mã hai lần", "Nhịp vẫn tiếp tục", "Người bán thấy luật cứng code_step_failed"] },
  { key: "late_frame", titleVi: "Chụp quá hạn", stepsVi: ["Nhịp 1 bị tính quá hạn", "Nhận hướng dẫn mới cho lần 2"] },
  { key: "service_busy_once", titleVi: "Hệ thống bận", stepsVi: ["Lần chấm đầu báo hệ thống bận", "Chụp lại không mất lượt"] },
  { key: "duplicate", titleVi: "Ảnh trùng hồ sơ khác", stepsVi: ["Chụp đủ 4 nhịp", "Người bán thấy Gợi ý từ chối do ảnh trùng"] },
  { key: "no_reference", titleVi: "Sản phẩm chưa có ảnh chuẩn", stepsVi: ["Chọn NOREF-06", "Người bán thấy Độ tin cậy thấp"] },
  { key: "analysis_failed", titleVi: "Phân tích lỗi", stepsVi: ["Chụp đủ 4 nhịp", "Người bán bấm Phân tích lại"] },
  { key: "batch_alert", titleVi: "Cảnh báo lỗi theo lô", stepsVi: ["Mở trang người bán", "Thấy thẻ cảnh báo lô MUG-01"] },
];
