import type { ApiErrorCode, ApiErrorDetails } from "@refundguard/contracts/types";

/** A non-2xx answer in the api_error_response envelope (docs/contracts/api.md §3). status 0 = network failure. */
export class ApiError extends Error {
  override name = "ApiError";
  constructor(
    readonly status: number,
    readonly code: ApiErrorCode,
    readonly messageVi: string,
    readonly details: ApiErrorDetails = {},
  ) {
    super(`${status} ${code}: ${messageVi}`);
  }
}

const FALLBACK_VI = "Có lỗi khi kết nối. Kiểm tra mạng rồi thử lại.";

function isEnvelope(v: unknown): v is { error: { code: ApiErrorCode; message_vi: string; details?: ApiErrorDetails | null } } {
  if (typeof v !== "object" || v === null || !("error" in v)) return false;
  const e = (v as { error: unknown }).error;
  return typeof e === "object" && e !== null && typeof (e as { code?: unknown }).code === "string";
}

export function errorFromBody(status: number, body: unknown): ApiError {
  if (isEnvelope(body)) {
    const { code, message_vi, details } = body.error;
    return new ApiError(status, code, message_vi || FALLBACK_VI, details ?? {});
  }
  return new ApiError(status, "internal_error", FALLBACK_VI);
}

export function networkError(): ApiError {
  return new ApiError(0, "internal_error", FALLBACK_VI);
}

/** Vietnamese text for any thrown value; the server's message_vi wins. */
export function errorMessageVi(err: unknown): string {
  return err instanceof ApiError ? err.messageVi : FALLBACK_VI;
}

export function isApiError(err: unknown, code?: ApiErrorCode): err is ApiError {
  return err instanceof ApiError && (code === undefined || err.code === code);
}
