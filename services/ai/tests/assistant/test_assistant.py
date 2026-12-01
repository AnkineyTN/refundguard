"""The assistant mode: one round, the step rules, the retries and the log (docs/contracts/ai.md section 6b)."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from app.entrypoint import handle
from app.llm.fake import FakeBadJSON, FakeTimeout
from app.schemas.generated import LlmTask, LlmTier
from tests.assistant.helpers import (
    ULID_CITED,
    ULID_OTHER,
    answer_output,
    json_reply,
    request,
    runner_with,
    tools_output,
)
from tests.entrypoint.helpers import contract_def_errors, example


class NoReads:
    """A frame reader that fails the test if it is used: the mode reads no image."""

    def read(self, s3_key: str) -> bytes:
        raise AssertionError(f"assistant must not read {s3_key}")


def call(payload: object, runner: Any) -> dict[str, Any]:
    return handle(payload, runner=runner, frames=NoReads())


def assert_valid_step(response: dict[str, Any]) -> None:
    assert "error" not in response
    assert contract_def_errors("assistant_step", response) == []
    assert contract_def_errors("assistant_step_rule", response) == []


def test_a_round_that_asks_for_tools_then_a_round_that_answers() -> None:
    runner, client = runner_with(json_reply(tools_output()), json_reply(answer_output()))

    first_payload = request()
    first_payload["input"]["steps"] = []
    first_payload["input"]["rounds_left"] = 4
    first = call(first_payload, runner)
    assert_valid_step(first)
    assert first["kind"] == "tools"
    assert first["answer_vi"] is None
    assert [c["tool"] for c in first["calls"]] == ["list_requests", "get_stats"]
    assert [u["attempt"] for u in first["llm_usage"]] == [1]

    second = call(request(), runner)
    assert_valid_step(second)
    assert second["kind"] == "answer"
    assert second["calls"] == []
    assert second["answer_vi"]
    assert len(client.calls) == 2


def test_llm_usage_has_every_attempt() -> None:
    runner, _client = runner_with(FakeBadJSON(), json_reply(answer_output()))
    response = call(request(), runner)
    assert_valid_step(response)
    assert [(u["attempt"], u["ok"]) for u in response["llm_usage"]] == [(1, False), (2, True)]
    assert all(u["task"] == "assistant" and u["tier"] == "fast" for u in response["llm_usage"])


def test_the_call_uses_the_fast_tier_with_no_image_and_a_1024_token_limit() -> None:
    runner, client = runner_with(json_reply(answer_output()))
    call(request(), runner)
    sent = client.calls[0]
    assert sent.task is LlmTask.assistant
    assert sent.tier is LlmTier.fast
    assert sent.images == ()
    assert sent.max_output_tokens == 1024


def test_rounds_left_zero_and_tools_is_called_again_once_with_a_correction() -> None:
    payload = request()
    payload["input"]["rounds_left"] = 0
    runner, client = runner_with(json_reply(tools_output()), json_reply(answer_output()))
    response = call(payload, runner)
    assert_valid_step(response)
    assert response["kind"] == "answer"
    assert len(client.calls) == 2
    assert "did not match the required JSON schema" in client.calls[1].user_text
    assert "no tool round is left" in client.calls[1].user_text
    assert [u["ok"] for u in response["llm_usage"]] == [False, True]


def test_rounds_left_zero_and_tools_twice_is_llm_bad_output_with_usage() -> None:
    payload = request()
    payload["input"]["rounds_left"] = 0
    runner, client = runner_with(json_reply(tools_output()), json_reply(tools_output()))
    response = call(payload, runner)
    assert response["error"]["code"] == "llm_bad_output"
    assert len(client.calls) == 2
    assert [u["attempt"] for u in response["error"]["llm_usage"]] == [1, 2]
    assert all(not u["ok"] for u in response["error"]["llm_usage"])
    assert contract_def_errors("ai_error_response", response) == []


def test_a_tools_step_with_an_answer_is_called_again_once() -> None:
    broken = {**tools_output(), "answer_vi": "Có 1 yêu cầu nghi giả."}
    runner, client = runner_with(json_reply(broken), json_reply(tools_output()))
    response = call(request(), runner)
    assert_valid_step(response)
    assert response["kind"] == "tools"
    assert len(client.calls) == 2
    assert "answer_vi" in client.calls[1].user_text


@pytest.mark.parametrize(
    "broken",
    [
        {"kind": "tools", "calls": []},
        {"kind": "answer", "calls": tools_output()["calls"]},
        {"kind": "answer", "answer_vi": None},
        {"kind": "tools", "cited_request_ids": [ULID_OTHER]},
    ],
)
def test_every_part_of_the_step_rule_is_checked_by_code(broken: dict[str, Any]) -> None:
    base = answer_output() if broken["kind"] == "answer" else tools_output()
    runner, client = runner_with(json_reply({**base, **broken}), json_reply({**base, **broken}))
    response = call(request(), runner)
    assert response["error"]["code"] == "llm_bad_output"
    assert len(client.calls) == 2


def test_the_output_has_no_field_for_a_shop_or_a_draft_text() -> None:
    runner, client = runner_with(
        json_reply({**answer_output(), "shop_id": "shop-b"}), json_reply({**answer_output(), "shop_id": "shop-b"})
    )
    response = call(request(), runner)
    assert response["error"]["code"] == "llm_bad_output"
    schema = client.calls[0].json_schema
    assert "shop_id" not in schema["properties"]
    assert set(schema["properties"]) == {"kind", "calls", "answer_vi", "cited_request_ids", "drafts"}


def test_a_transient_error_is_retried_once_at_most_for_the_assistant() -> None:
    runner, client = runner_with(FakeTimeout(), FakeTimeout(), json_reply(answer_output()), max_retries=5)
    response = call(request(), runner)
    assert response["error"]["code"] == "llm_timeout"
    assert len(client.calls) == 2
    assert [u["attempt"] for u in response["error"]["llm_usage"]] == [1, 2]


def test_a_transient_error_then_an_answer_is_a_valid_step() -> None:
    runner, _client = runner_with(FakeTimeout(), json_reply(answer_output()))
    response = call(request(), runner)
    assert_valid_step(response)
    assert [u["ok"] for u in response["llm_usage"]] == [False, True]


def test_the_log_has_no_question_history_answer_or_tool_result(caplog: pytest.LogCaptureFixture) -> None:
    secret_question = "SECRET-QUESTION-4711"
    secret_history = "SECRET-HISTORY-4711"
    secret_answer = "SECRET-ANSWER-4711"
    secret_name = "SECRET-PRODUCT-4711"
    secret_complaint = "SECRET-COMPLAINT-4711"
    secret_note = "SECRET-NOTE-4711"
    secret_explanation = "SECRET-EXPLANATION-4711"
    payload = request()
    payload["input"]["message"] = secret_question
    payload["input"]["history"][0]["text"] = secret_history
    payload["input"]["steps"][0]["result"]["data"]["requests"][0]["items"][0]["product_name"] = secret_name
    detail = example("assistant_tool_result.get-request")
    items = detail["data"]["request"]["items"]
    items[0]["complaint_text"] = secret_complaint
    items[0]["signals"][0]["explanation_vi"] = secret_explanation
    items[2]["decision"]["note"] = secret_note
    get_request_call = {"tool": "get_request", "request_id": ULID_CITED, "label": None, "status": None}
    get_request_call |= {"order_code": None, "days": None}
    payload["input"]["steps"].append({"call": get_request_call, "result": detail})
    runner, _client = runner_with(FakeBadJSON(text=secret_answer), json_reply(answer_output(answer_vi=secret_answer)))
    caplog.set_level(logging.DEBUG)
    response = call(payload, runner)
    assert response["answer_vi"] == secret_answer  # it is in the answer, and only there
    secrets = (
        secret_question,
        secret_history,
        secret_answer,
        secret_name,
        secret_complaint,
        secret_note,
        secret_explanation,
    )
    for fragment in secrets:
        assert fragment not in caplog.text
    assert "mode=assistant" in caplog.text


def test_the_assistant_log_line_has_the_kind_and_the_number_of_tool_calls(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    first_payload = request()
    first_payload["input"]["steps"] = []
    first_payload["input"]["rounds_left"] = 4
    runner, _client = runner_with(json_reply(tools_output()), json_reply(answer_output()))
    call(first_payload, runner)
    call(request(), runner)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ai_request mode=assistant")]
    assert len(lines) == 2
    assert "kind=tools tool_calls=2" in lines[0]
    assert "kind=answer tool_calls=0" in lines[1]


def test_a_bad_request_is_bad_input_and_calls_no_model() -> None:
    payload = request()
    payload["input"]["rounds_left"] = 9
    runner, client = runner_with(json_reply(answer_output()))
    response = call(payload, runner)
    assert response["error"]["code"] == "bad_input"
    assert client.calls == []
