from __future__ import annotations

import base64
import dataclasses

import pytest

from app.llm.errors import (
    LLMBadOutputError,
    LLMBadRequestError,
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.llm.types import ImageInput, LLMCall, RawLLMResponse
from app.schemas.generated import AiErrorCode, LlmTask, LlmTier


@pytest.mark.parametrize(
    ("error_cls", "code"),
    [
        (LLMTimeoutError, AiErrorCode.llm_timeout),
        (LLMRateLimitError, AiErrorCode.llm_rate_limited),
        (LLMUnavailableError, AiErrorCode.llm_unavailable),
        (LLMBadOutputError, AiErrorCode.llm_bad_output),
        (LLMRefusedError, AiErrorCode.llm_refused),
        (LLMBadRequestError, AiErrorCode.llm_bad_request),
        (LLMConfigError, AiErrorCode.llm_config),
    ],
)
def test_every_error_has_its_contract_code_and_empty_usages(error_cls: type[LLMError], code: AiErrorCode) -> None:
    error = error_cls("boom")
    assert isinstance(error, LLMError)
    assert error.code is code
    assert error_cls.code is code
    assert error.usages == []
    assert str(error) == "boom"


def test_rate_limit_error_carries_retry_after() -> None:
    assert LLMRateLimitError("slow", retry_after_s=2.5).retry_after_s == 2.5
    assert LLMRateLimitError("slow").retry_after_s is None


def test_errors_do_not_share_the_usages_list() -> None:
    first, second = LLMTimeoutError(), LLMTimeoutError()
    first.usages.append(object())  # type: ignore[arg-type]
    assert second.usages == []


def test_error_can_carry_the_billed_tokens_of_a_response_that_was_received() -> None:
    error = LLMRefusedError("refused", input_tokens=500, output_tokens=7, served_model="claude-sonnet-5-5")
    assert (error.input_tokens, error.output_tokens, error.served_model) == (500, 7, "claude-sonnet-5-5")
    assert LLMRefusedError().input_tokens == 0
    assert LLMRefusedError().served_model is None


def test_image_input_defaults_to_jpeg_and_is_immutable() -> None:
    image = ImageInput(data_b64="AAAA")
    assert image.media_type == "image/jpeg"
    with pytest.raises(dataclasses.FrozenInstanceError):
        image.data_b64 = "BBBB"  # type: ignore[misc]


def test_image_input_from_bytes_is_standard_base64_without_newlines() -> None:
    payload = bytes(range(256)) * 10
    image = ImageInput.from_bytes(payload, "image/png")
    assert image.media_type == "image/png"
    assert "\n" not in image.data_b64
    assert base64.b64decode(image.data_b64) == payload


def test_llm_call_and_raw_response_are_frozen_dataclasses() -> None:
    call = LLMCall(
        task=LlmTask.classify,
        tier=LlmTier.fast,
        model="m",
        system="s",
        user_text="u",
        images=(),
        json_schema={},
        max_output_tokens=10,
        timeout_s=1.0,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        call.model = "other"  # type: ignore[misc]
    response = RawLLMResponse(text="{}", input_tokens=1, output_tokens=2, model="m")
    with pytest.raises(dataclasses.FrozenInstanceError):
        response.text = "x"  # type: ignore[misc]
