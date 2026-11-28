import type { RefundReason } from "@refundguard/contracts/types";
import type { S } from "@/api/client";

/** BR-05 */
export const REASON_VI: Record<RefundReason, string> = {
  damaged: "Hàng lỗi / hư hỏng",
  wrong_item: "Giao sai hàng",
  missing_parts: "Thiếu hàng / phụ kiện",
  not_as_described: "Không đúng mô tả",
};

export const BUYER_STATUS_VI: Record<S<"BuyerStatus">, { title: string; body: string }> = {
  in_progress: { title: "Đang chờ bạn chụp ảnh", body: "Chụp theo hướng dẫn từng bước ngay trên điện thoại. Cần giấy và bút." },
  under_review: { title: "Đã gửi, shop đang xem xét", body: "Ảnh của bạn đã được gửi. Shop sẽ phản hồi sớm; bạn có thể đóng trang này." },
  reshoot_requested: { title: "Shop yêu cầu chụp lại", body: "Shop cần thêm ảnh rõ hơn. Bấm Bắt đầu chụp để làm lại." },
  accepted: { title: "Shop đã chấp nhận yêu cầu", body: "Yêu cầu hoàn tiền/trả hàng của bạn đã được chấp nhận." },
  rejected: { title: "Shop đã từ chối yêu cầu", body: "Yêu cầu của bạn chưa được chấp nhận." },
};
