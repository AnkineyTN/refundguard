"""HttpError: the internal exception behind every non-2xx response (docs/contracts/api.md section 3).

A route raises `HttpError(status, code, message_vi, details)`; the handler turns it into an `ApiErrorResponse`.
It is not called ApiError so it is never confused with the generated `ApiError` model.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from app.schemas.generated import ApiError, ApiErrorCode, ApiErrorDetails, ApiErrorResponse, ApiFieldError

# `details.fields` is capped so a hostile body cannot make the response huge.
MAX_FIELD_ERRORS = 20
_MAX_FIELD_NAME = 100  # contracts/api-common.schema.json#/$defs/api_field_error


class HttpError(Exception):
    """Raise from a route to answer with an error status and an `ApiErrorResponse` body.

    `message_vi` is shown to people. It never reaches logs: `str()` and `repr()` carry only the status and code.
    The envelope is built here, so a bad code, message or details fails where the error is raised.
    """

    def __init__(
        self,
        status: int,
        code: ApiErrorCode | str,
        message_vi: str,
        details: ApiErrorDetails | Mapping[str, Any] | None = None,
    ) -> None:
        if not 400 <= status <= 599:
            raise ValueError(f"status must be an HTTP error status, got {status}")
        error_code = ApiErrorCode(code)
        if details is None:
            details_model = ApiErrorDetails()
        elif isinstance(details, ApiErrorDetails):
            details_model = details
        else:
            details_model = ApiErrorDetails.model_validate(details)
        super().__init__(status, error_code.value)
        self.status = status
        self.code = error_code
        self.message_vi = message_vi
        self.details = details_model
        self.response_model = ApiErrorResponse(
            error=ApiError(code=error_code, message_vi=message_vi, details=details_model)
        )

    def __str__(self) -> str:
        return f"HTTP {self.status} {self.code.value}"


# ----------------------------------------------------------------------- errors the framework raises


def not_found() -> HttpError:
    return HttpError(404, ApiErrorCode.not_found, "Không tìm thấy đường dẫn này.")


def forbidden() -> HttpError:
    return HttpError(403, ApiErrorCode.forbidden, "Bạn không có quyền truy cập.")


def internal_error() -> HttpError:
    return HttpError(500, ApiErrorCode.internal_error, "Hệ thống đang gặp lỗi. Bạn thử lại sau ít phút.")


def validation_failed(fields: list[ApiFieldError]) -> HttpError:
    """400 for a body that does not fit its schema; `details.fields` says which fields."""
    return HttpError(
        400,
        ApiErrorCode.validation_failed,
        "Dữ liệu gửi lên chưa hợp lệ. Bạn kiểm tra lại rồi thử lại.",
        ApiErrorDetails(fields=fields),
    )


def body_invalid(message_vi: str) -> HttpError:
    """400 for a body that cannot be read at all (not JSON, wrong content type, empty)."""
    return validation_failed([ApiFieldError(field="body", message_vi=message_vi)])


# ------------------------------------------------------------------ errors of the account endpoints (C2a)


def unauthenticated() -> HttpError:
    """401 for no session, or one that cannot be trusted. One text for every reason, so a caller learns nothing."""
    return HttpError(401, ApiErrorCode.unauthenticated, "Bạn cần đăng nhập để tiếp tục.")


def invalid_credentials() -> HttpError:
    """401 for a wrong phone number or a wrong password: the same words for both (api.md section 2)."""
    return HttpError(401, ApiErrorCode.invalid_credentials, "Số điện thoại hoặc mật khẩu chưa đúng.")


def login_locked(retry_after_s: int) -> HttpError:
    """429 while a phone number is locked. It says the same whether or not the number has an account."""
    minutes = -(-retry_after_s // 60)  # rounded up, so "1 phút" is never shown for 61 seconds
    return HttpError(
        429,
        ApiErrorCode.login_locked,
        f"Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau {minutes} phút.",
        {"retry_after_s": retry_after_s},
    )


def phone_taken() -> HttpError:
    return HttpError(
        409,
        ApiErrorCode.phone_taken,
        "Số điện thoại này đã được đăng ký. Bạn hãy đăng nhập hoặc dùng số khác.",
    )


# ------------------------------------------------------------ errors of the product and order endpoints (C2b)


def product_not_found(message_vi: str = "Không tìm thấy sản phẩm này trong shop của bạn.") -> HttpError:
    return HttpError(404, ApiErrorCode.product_not_found, message_vi)


def order_not_found() -> HttpError:
    return HttpError(404, ApiErrorCode.order_not_found, "Không tìm thấy đơn hàng này. Bạn kiểm tra lại mã đơn nhé.")


def order_code_taken() -> HttpError:
    return HttpError(409, ApiErrorCode.order_code_taken, "Mã đơn này đã có trong shop. Bạn hãy dùng mã khác.")


def order_fully_requested() -> HttpError:
    """409 `request_exists` at the order lookup: every line of the order already has an open request."""
    return HttpError(409, ApiErrorCode.request_exists, "Đơn này đã gửi yêu cầu.")


def lookup_locked(retry_after_s: int) -> HttpError:
    """429 while an IP address has used up its wrong order codes. Right and wrong codes get it alike."""
    minutes = -(-retry_after_s // 60)
    return HttpError(
        429,
        ApiErrorCode.lookup_locked,
        f"Bạn đã tra mã đơn sai quá nhiều lần. Vui lòng thử lại sau {minutes} phút.",
        {"retry_after_s": retry_after_s},
    )


# ------------------------------------------------------------------- pydantic errors -> details.fields

_FIELD_MESSAGES_VI: dict[str, str] = {
    "missing": "Thiếu thông tin này.",
    "extra_forbidden": "Trường này không được hỗ trợ.",
    "json_invalid": "Nội dung không phải JSON hợp lệ.",
    "string_too_short": "Nội dung quá ngắn.",
    "string_too_long": "Nội dung quá dài.",
    "too_short": "Danh sách có quá ít phần tử.",
    "too_long": "Danh sách có quá nhiều phần tử.",
    "string_pattern_mismatch": "Định dạng chưa đúng.",
    "literal_error": "Giá trị không nằm trong các lựa chọn cho phép.",
    "enum": "Giá trị không nằm trong các lựa chọn cho phép.",
    "greater_than": "Giá trị quá nhỏ.",
    "greater_than_equal": "Giá trị quá nhỏ.",
    "less_than": "Giá trị quá lớn.",
    "less_than_equal": "Giá trị quá lớn.",
}
_TYPE_MESSAGE_VI = "Kiểu dữ liệu chưa đúng."
_DEFAULT_MESSAGE_VI = "Giá trị không hợp lệ."


def _message_vi(error_type: str) -> str:
    if error_type in _FIELD_MESSAGES_VI:
        return _FIELD_MESSAGES_VI[error_type]
    if error_type.endswith(("_type", "_parsing")):
        return _TYPE_MESSAGE_VI
    return _DEFAULT_MESSAGE_VI


def fields_from_validation_error(error: ValidationError) -> list[ApiFieldError]:
    """One entry per failing field: its dotted path and a fixed Vietnamese message.

    The message depends on the kind of failure only. It never repeats what the sender typed, because that may be a
    name or a phone number (AGENTS.md rule 9).
    """
    fields: list[ApiFieldError] = []
    for item in error.errors(include_url=False, include_context=False, include_input=False)[:MAX_FIELD_ERRORS]:
        path = ".".join(str(part) for part in item["loc"]) or "body"
        fields.append(ApiFieldError(field=path[:_MAX_FIELD_NAME], message_vi=_message_vi(item["type"])))
    return fields


# -------------------------------------------------------------- errors of the request and capture endpoints (C2c)


def item_not_in_order() -> HttpError:
    """422: an `item_id` that is not a line of the order. Not counted as a wrong order code."""
    return HttpError(
        422, ApiErrorCode.item_not_in_order, "Có sản phẩm không thuộc đơn hàng này. Bạn tải lại trang rồi chọn lại."
    )


def request_exists() -> HttpError:
    """409 at the submit: a chosen line is already in an open request."""
    return HttpError(409, ApiErrorCode.request_exists, "Sản phẩm này đã gửi yêu cầu.")


def beat_not_ready() -> HttpError:
    return HttpError(409, ApiErrorCode.beat_not_ready, "Nhịp này chưa được mở. Bạn quay lại nhịp hiện tại nhé.")


def session_complete() -> HttpError:
    return HttpError(409, ApiErrorCode.session_complete, "Bạn đã chụp xong tất cả các nhịp.")


def invalid_state() -> HttpError:
    return HttpError(
        409,
        ApiErrorCode.invalid_state,
        "Thao tác này không còn phù hợp với trạng thái hiện tại. Bạn tải lại trang nhé.",
    )


def already_decided() -> HttpError:
    """409 at the seller's decision (15): an item of the body already has a decision. Only reopening starts again."""
    return HttpError(409, ApiErrorCode.already_decided, "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu.")


def session_expired() -> HttpError:
    return HttpError(410, ApiErrorCode.session_expired, "Phiên chụp đã hết hạn. Bạn gửi lại yêu cầu để chụp lại.")


def beat_closed() -> HttpError:
    return HttpError(410, ApiErrorCode.beat_closed, "Nhịp này đã hết giờ.")


def frame_too_large() -> HttpError:
    return HttpError(413, ApiErrorCode.frame_too_large, "Ảnh quá lớn. Bạn chụp lại nhé.")


def frames_missing() -> HttpError:
    return HttpError(422, ApiErrorCode.frames_missing, "Chưa tải đủ ảnh lên. Bạn chụp lại nhé.")


def ai_unavailable() -> HttpError:
    return HttpError(502, ApiErrorCode.ai_unavailable, "Hệ thống đang bận. Bạn thử gửi lại sau ít phút.")


def daily_cap_reached() -> HttpError:
    return HttpError(
        503, ApiErrorCode.daily_cap_reached, "Hệ thống đã đạt giới hạn trong ngày. Bạn quay lại vào ngày mai nhé."
    )


def session_moved() -> HttpError:
    return HttpError(409, ApiErrorCode.session_moved, "Phiên chụp đã chuyển sang thiết bị khác.")


def handoff_invalid() -> HttpError:
    return HttpError(
        410, ApiErrorCode.handoff_invalid, "Mã QR không dùng được nữa. Bạn quét lại mã mới trên máy tính nhé."
    )


# ------------------------------------------------------------------------------------ daily rate limits (C4)


def rate_limited(retry_after_s: int) -> HttpError:
    """429 when a daily limit (per IP, or per shop) is used up. `retry_after_s` runs to 00:00 UTC of the next day."""
    return HttpError(
        429,
        ApiErrorCode.rate_limited,
        "Bạn đã gửi quá nhiều lần trong ngày. Vui lòng thử lại vào ngày mai.",
        {"retry_after_s": retry_after_s},
    )


# ------------------------------------------------------------ errors of editing products and orders (C2e)


def product_in_use() -> HttpError:
    return HttpError(409, ApiErrorCode.product_in_use, "Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được.")


def order_has_requests() -> HttpError:
    return HttpError(409, ApiErrorCode.order_has_requests, "Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được.")
