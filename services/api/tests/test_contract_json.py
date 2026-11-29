"""to_contract_json: the wire form leaves unset optional fields out and keeps explicit nulls."""

from __future__ import annotations

from pathlib import Path

from app.schemas import contract_json, generated
from app.schemas.contract_json import to_contract_json
from tests.contract_schema import REPO_ROOT, assert_matches_schema


def test_is_the_same_file_as_the_ai_service_copy() -> None:
    mine = Path(contract_json.__file__).read_text(encoding="utf-8")
    theirs = (REPO_ROOT / "services" / "ai" / "app" / "schemas" / "contract_json.py").read_text(encoding="utf-8")
    assert mine == theirs


def test_unset_optional_fields_are_omitted() -> None:
    details = generated.ApiErrorDetails()
    assert to_contract_json(details) == {}
    assert to_contract_json(generated.ApiErrorDetails(retry_after_s=30)) == {"retry_after_s": 30}


def test_error_envelope_always_has_details() -> None:
    envelope = generated.ApiErrorResponse(
        error=generated.ApiError(
            code=generated.ApiErrorCode.not_found,
            message_vi="Không tìm thấy.",
            details=generated.ApiErrorDetails(),
        )
    )
    data = to_contract_json(envelope)
    assert data == {"error": {"code": "not_found", "message_vi": "Không tìm thấy.", "details": {}}}
    assert_matches_schema("api_error_response", data)
