import type { components } from "@refundguard/contracts/bff";

export type ErrorCode = components["schemas"]["ErrorCode"] | "NETWORK_ERROR";

export class ApiError extends Error {
  override name = "ApiError";
  constructor(
    readonly status: number,
    readonly code: ErrorCode,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

const MESSAGES_VI: Partial<Record<ErrorCode, string>> = {
  VALIDATION_FAILED: "Thông tin chưa hợp lệ. Kiểm tra lại giúp bạn nhé.",
  UNAUTHENTICATED: "Phiên đã hết. Vui lòng mở lại link theo dõi hoặc đăng nhập.",
  FORBIDDEN: "Bạn không có quyền xem hồ sơ này.",
  NOT_FOUND: "Không tìm thấy.",
  INVALID_STATE: "Thao tác không hợp lệ ở trạng thái hiện tại.",
  REQUEST_ALREADY_OPEN: "Đơn này đã có một hồ sơ đang mở.",
  NO_ATTEMPTS_LEFT: "Đã hết lượt.",
  ALREADY_EXISTS: "Đã tồn tại.",
  CHALLENGE_EXPIRED: "Phiên chụp đã hết hạn.",
  STEP_DEADLINE_EXCEEDED: "Đã quá thời gian cho nhịp này.",
  PAYLOAD_TOO_LARGE: "Ảnh quá lớn.",
  UNSUPPORTED_MEDIA: "Định dạng ảnh không được hỗ trợ.",
  RATE_LIMITED: "Bạn thao tác quá nhanh. Thử lại sau ít phút.",
  AI_UNAVAILABLE: "Hệ thống đang bận. Thử lại sau.",
  NETWORK_ERROR: "Mất kết nối. Kiểm tra mạng rồi thử lại.",
};

export function errorMessageVi(err: unknown): string {
  if (err instanceof ApiError) return MESSAGES_VI[err.code] ?? err.message;
  return MESSAGES_VI.NETWORK_ERROR!;
}
