"""The ``extra_beat`` mode of the entrypoint: no model, no image, a result or ``bad_input``."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from app.entrypoint import handle
from app.llm.fake import FakeLLMClient, fake_runner
from tests.entrypoint.helpers import SECRET_PRODUCT, contract_def_errors, example


class NoReads:
    """A frame reader that fails the test if it is used: the mode reads no image."""

    def read(self, s3_key: str) -> bytes:
        raise AssertionError(f"extra_beat must not read {s3_key}")


def call(payload: object) -> tuple[dict[str, Any], FakeLLMClient]:
    client = FakeLLMClient(script={})
    return handle(payload, runner=fake_runner(client), frames=NoReads()), client


def request() -> dict[str, Any]:
    return example("ai_extra_beat_request.docs")


def test_the_documented_request_gets_a_valid_result_without_a_model_call() -> None:
    response, client = call(request())
    assert "error" not in response
    assert response["reason"] == "ok"
    assert response["target_signal"] == "damage_consistency"
    assert response["beat"]["role"] == "extra"
    assert response["beat"]["template_id"] == "extra_damage_angle"
    assert response["llm_usage"] == []
    assert client.calls == []
    assert contract_def_errors("extra_beat_result", response) == []
    assert contract_def_errors("extra_beat_result_rule", response) == []


def test_a_reason_without_a_beat_is_a_result_not_an_error() -> None:
    payload = request()
    payload["input"]["verdict"]["label"] = "trusted"
    response, _client = call(payload)
    assert response["reason"] == "label_not_eligible"
    assert response["beat"] is None
    assert response["target_signal"] is None
    assert contract_def_errors("extra_beat_result", response) == []


def test_a_verdict_of_another_item_is_bad_input() -> None:
    payload = request()
    payload["input"]["item_id"] = "i2"
    response, client = call(payload)
    assert response["error"]["code"] == "bad_input"
    assert response["error"]["llm_usage"] == []
    assert client.calls == []


def test_an_invalid_request_is_bad_input_and_the_message_holds_no_payload_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = request()
    payload["input"]["product_name"] = SECRET_PRODUCT
    payload["input"]["group"] = "not_verifiable"
    with caplog.at_level(logging.INFO):
        response, _client = call(payload)
    assert response["error"]["code"] == "bad_input"
    assert SECRET_PRODUCT not in str(response)
    assert SECRET_PRODUCT not in caplog.text
    assert "mode=extra_beat outcome=bad_input" in caplog.text


def test_the_ok_request_is_logged_with_no_model_call(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        call(request())
    assert "mode=extra_beat outcome=ok" in caplog.text
    assert "llm_calls=0 cost_usd_micros=0" in caplog.text
