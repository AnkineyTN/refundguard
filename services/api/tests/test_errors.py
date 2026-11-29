"""HttpError: the internal exception behind every non-2xx response (ApiErrorResponse, api.md section 3)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from app.errors import HttpError
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import ApiErrorCode, ApiErrorDetails, ApiErrorResponse, ApiFieldError
from tests.contract_schema import assert_matches_schema


def _wire(error: HttpError) -> dict[str, Any]:
    return to_contract_json(error.response_model)


def test_builds_the_error_envelope() -> None:
    error = HttpError(404, "shop_not_found", "Không tìm thấy shop này.")
    assert (error.status, error.code, error.message_vi) == (404, "shop_not_found", "Không tìm thấy shop này.")
    assert _wire(error) == {
        "error": {"code": "shop_not_found", "message_vi": "Không tìm thấy shop này.", "details": {}}
    }
    assert_matches_schema("api_error_response", _wire(error))


def test_code_may_be_the_enum_or_its_string() -> None:
    from_enum = HttpError(403, ApiErrorCode.forbidden, "Không có quyền.")
    from_text = HttpError(403, "forbidden", "Không có quyền.")
    assert from_enum.code is from_text.code is ApiErrorCode.forbidden


def test_details_may_be_a_dict() -> None:
    error = HttpError(429, "login_locked", "Đăng nhập sai quá nhiều lần.", {"retry_after_s": 900})
    assert _wire(error)["error"] == {
        "code": "login_locked",
        "message_vi": "Đăng nhập sai quá nhiều lần.",
        "details": {"retry_after_s": 900},
    }
    assert error.details.retry_after_s == 900


def test_details_may_be_the_generated_model() -> None:
    fields = [ApiFieldError(field="phone", message_vi="Số điện thoại chưa đúng.")]
    error = HttpError(400, "validation_failed", "Dữ liệu chưa hợp lệ.", ApiErrorDetails(fields=fields))
    data = _wire(error)
    assert data["error"]["details"] == {"fields": [{"field": "phone", "message_vi": "Số điện thoại chưa đúng."}]}
    assert_matches_schema("api_error_response", data)


def test_missing_details_become_an_empty_object() -> None:
    assert HttpError(500, "internal_error", "Lỗi hệ thống.").details == ApiErrorDetails()
    assert _wire(HttpError(500, "internal_error", "Lỗi hệ thống."))["error"]["details"] == {}


def test_is_an_exception_with_a_message_free_of_user_text() -> None:
    error = HttpError(404, "order_not_found", "Không tìm thấy mã đơn DH-SECRET.")
    assert isinstance(error, Exception)
    # The text shown to people never ends up in logs or tracebacks through str().
    assert "DH-SECRET" not in str(error)
    assert "order_not_found" in str(error)
    assert "404" in str(error)


def test_the_response_model_is_the_generated_envelope() -> None:
    error = HttpError(409, "request_exists", "Đơn này đã gửi yêu cầu.")
    assert isinstance(error.response_model, ApiErrorResponse)
    assert error.response_model.error.code is ApiErrorCode.request_exists


def test_unknown_code_is_rejected() -> None:
    with pytest.raises(ValueError):
        HttpError(400, "made_up_code", "x")


@pytest.mark.parametrize("status", [0, 200, 204, 399, 600, -1])
def test_status_must_be_an_error_status(status: int) -> None:
    with pytest.raises(ValueError):
        HttpError(status, "internal_error", "x")


@pytest.mark.parametrize("message", ["", "x" * 301])
def test_message_must_fit_the_contract(message: str) -> None:
    with pytest.raises(ValidationError):
        HttpError(400, "validation_failed", message)


def test_bad_details_are_rejected_when_the_error_is_built() -> None:
    with pytest.raises(ValidationError):
        HttpError(429, "login_locked", "x", {"retry_after_s": -5})
    with pytest.raises(ValidationError):
        HttpError(429, "login_locked", "x", {"unknown": 1})
