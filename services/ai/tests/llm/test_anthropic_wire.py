"""The adapter driven through the real SDK client, with the HTTP layer replaced by ``httpx2.MockTransport``.

Nothing leaves the process. These tests check what really goes on the wire (URL, headers, JSON body, per-request
timeout) and that the SDK's own exceptions, built from real HTTP responses, are mapped as the contract says.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2
import pytest

from app.llm.anthropic_client import ANTHROPIC_API_BASE_URL, AnthropicClient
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
from app.llm.schema import to_provider_schema
from app.llm.types import ImageInput, LLMCall
from app.schemas.generated import LlmTask, LlmTier
from tests.llm.fake_sdk import AMBIENT_SDK_ENVIRONMENT, with_mock_transport
from tests.llm.helpers import GOOD, HAIKU, SONNET, Answer, build_runner

Handler = Callable[[httpx2.Request], httpx2.Response]


class Wire:
    """Records every request the SDK makes and answers with ``handler``."""

    def __init__(self, handler: Handler) -> None:
        self.requests: list[httpx2.Request] = []
        self._handler = handler
        self.client = anthropic.Anthropic(
            api_key="dummy-key-wire-test",
            max_retries=0,
            base_url=ANTHROPIC_API_BASE_URL,
            http_client=httpx2.Client(transport=httpx2.MockTransport(self._answer)),
        )

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self._handler(request)

    @property
    def adapter(self) -> AnthropicClient:
        return AnthropicClient(client=self.client)

    def body(self, index: int = 0) -> dict[str, Any]:
        parsed = json.loads(self.requests[index].content)
        assert isinstance(parsed, dict)
        return parsed


def reply(
    text: str | None = json.dumps(GOOD),
    *,
    stop_reason: str = "end_turn",
    model: str = HAIKU,
    input_tokens: int = 1500,
    output_tokens: int = 200,
    thinking: bool = False,
) -> Handler:
    content: list[dict[str, Any]] = []
    if thinking:
        content.append({"type": "thinking", "thinking": "hmm", "signature": "sig"})
    if text is not None:
        content.append({"type": "text", "text": text})
    body = {
        "id": "msg_wire",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }
    return lambda request: httpx2.Response(200, json=body)


def error_reply(status: int, error_type: str, message: str, headers: dict[str, str] | None = None) -> Handler:
    body = {"type": "error", "error": {"type": error_type, "message": message}}
    return lambda request: httpx2.Response(status, json=body, headers=headers)


def make_call(tier: LlmTier = LlmTier.fast, *, images: int = 1) -> LLMCall:
    fast = tier is LlmTier.fast
    return LLMCall(
        task=LlmTask.check_beat if fast else LlmTask.assess,
        tier=tier,
        model=HAIKU if fast else SONNET,
        system="system prompt",
        user_text="the question",
        images=tuple(ImageInput(data_b64="AAAA") for _ in range(images)),
        json_schema=Answer.model_json_schema(),
        max_output_tokens=1024 if fast else 4096,
        timeout_s=10.0 if fast else 45.0,
    )


# --------------------------------------------------------------------------- what is sent


def test_a_fast_call_is_one_post_to_the_messages_endpoint_with_exactly_the_documented_body() -> None:
    wire = Wire(reply())
    wire.adapter.complete_json(make_call(LlmTier.fast))
    (request,) = wire.requests
    assert request.method == "POST"
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == "dummy-key-wire-test"
    assert "anthropic-beta" not in request.headers
    body = wire.body()
    assert set(body) == {"max_tokens", "messages", "model", "output_config", "system", "thinking"}
    assert body["model"] == HAIKU
    assert body["max_tokens"] == 1024
    assert body["system"] == "system prompt"
    assert body["thinking"] == {"type": "disabled"}
    assert body["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": to_provider_schema(Answer.model_json_schema())},
    }
    content = body["messages"][0]["content"]
    assert [block["type"] for block in content] == ["image", "text"]
    assert content[0]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}


def test_the_timeout_of_the_call_is_the_timeout_of_the_http_request() -> None:
    wire = Wire(reply())
    wire.adapter.complete_json(make_call(LlmTier.fast))
    wire.adapter.complete_json(make_call(LlmTier.strong))
    fast, strong = (request.extensions["timeout"] for request in wire.requests)
    assert fast == {"connect": 10.0, "read": 10.0, "write": 10.0, "pool": 10.0}
    assert strong == {"connect": 45.0, "read": 45.0, "write": 45.0, "pool": 45.0}


def test_a_strong_call_sends_no_thinking_parameter() -> None:
    wire = Wire(reply(model=SONNET))
    wire.adapter.complete_json(make_call(LlmTier.strong))
    assert set(wire.body()) == {"max_tokens", "messages", "model", "output_config", "system"}
    assert str(wire.requests[0].url) == "https://api.anthropic.com/v1/messages"


def test_server_side_fallbacks_use_the_beta_route_with_the_beta_header_and_the_fallbacks_field() -> None:
    wire = Wire(reply(model="claude-sonnet-5"))
    adapter = AnthropicClient(client=wire.client, strong_fallbacks="default")
    adapter.complete_json(make_call(LlmTier.strong))
    (request,) = wire.requests
    assert request.url.path == "/v1/messages"
    assert request.url.params["beta"] == "true"
    assert request.headers["anthropic-beta"] == "server-side-fallback-2026-07-01"
    body = wire.body()
    assert body["fallbacks"] == "default"
    assert "thinking" not in body


@pytest.mark.parametrize("fallbacks", ["off", "default"])
def test_nothing_in_the_environment_changes_the_credentials_or_the_destination(
    monkeypatch: pytest.MonkeyPatch, fallbacks: str
) -> None:
    for name, value in AMBIENT_SDK_ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    built_like_the_factory = AnthropicClient("dummy-key-wire-test").sdk
    mocked, seen = with_mock_transport(built_like_the_factory)
    adapter = AnthropicClient(client=mocked, strong_fallbacks=fallbacks)  # type: ignore[arg-type]
    adapter.complete_json(make_call(LlmTier.fast))
    adapter.complete_json(make_call(LlmTier.strong))
    fast, strong = seen
    for request in seen:
        assert request.url.scheme == "https"
        assert request.url.host == "api.anthropic.com"
        assert request.headers["x-api-key"] == "dummy-key-wire-test"
        assert "authorization" not in request.headers
        assert "traceparent" not in request.headers  # the SDK's tracing and propagation are off
        sent = str(request.url) + "\n" + "\n".join(f"{name}: {value}" for name, value in request.headers.items())
        assert "AMBIENT" not in sent and "gateway.invalid" not in sent
    assert "anthropic-beta" not in fast.headers
    if fallbacks == "default":
        assert strong.headers["anthropic-beta"] == "server-side-fallback-2026-07-01"
    else:
        assert "anthropic-beta" not in strong.headers


# --------------------------------------------------------------------------- what comes back


def test_a_normal_answer_is_read_from_the_wire() -> None:
    wire = Wire(reply('{"x": 1}', input_tokens=1234, output_tokens=56))
    raw = wire.adapter.complete_json(make_call())
    assert (raw.text, raw.input_tokens, raw.output_tokens, raw.model) == ('{"x": 1}', 1234, 56, HAIKU)


def test_a_dated_snapshot_in_the_response_is_priced_as_the_model_that_was_asked_for() -> None:
    wire = Wire(reply(model="claude-haiku-5-5-20261001", input_tokens=1500, output_tokens=200))
    runner, _ = build_runner(wire.adapter)
    result = runner.run(task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u")
    assert result.model == "claude-haiku-5-5-20261001"
    assert result.usages[0].cost_usd_micros == 250


def test_thinking_blocks_before_the_text_are_skipped() -> None:
    raw = Wire(reply('{"y": 2}', thinking=True, model=SONNET)).adapter.complete_json(make_call(LlmTier.strong))
    assert raw.text == '{"y": 2}'


def test_a_refusal_on_the_wire_is_a_refusal_with_its_tokens() -> None:
    wire = Wire(reply(None, stop_reason="refusal", input_tokens=900, output_tokens=3))
    with pytest.raises(LLMRefusedError) as info:
        wire.adapter.complete_json(make_call())
    assert (info.value.input_tokens, info.value.output_tokens) == (900, 3)


def test_a_refusals_policy_category_is_reported_but_its_free_text_explanation_is_not() -> None:
    body = {
        "id": "msg_wire",
        "type": "message",
        "role": "assistant",
        "model": HAIKU,
        "content": [],
        "stop_reason": "refusal",
        "stop_sequence": None,
        "stop_details": {"type": "refusal", "category": "cyber", "explanation": "EXPLANATION-CANARY"},
        "usage": {"input_tokens": 900, "output_tokens": 3},
    }
    wire = Wire(lambda request: httpx2.Response(200, json=body))
    with pytest.raises(LLMRefusedError) as info:
        wire.adapter.complete_json(make_call())
    assert "category=cyber" in str(info.value)
    assert "EXPLANATION-CANARY" not in str(info.value)


def test_a_refusal_without_details_has_no_category() -> None:
    wire = Wire(reply(None, stop_reason="refusal"))
    with pytest.raises(LLMRefusedError) as info:
        wire.adapter.complete_json(make_call())
    assert "category" not in str(info.value)


def test_a_cut_off_answer_on_the_wire_is_bad_output() -> None:
    wire = Wire(reply('{"hand_visible": tr', stop_reason="max_tokens", output_tokens=1024))
    with pytest.raises(LLMBadOutputError) as info:
        wire.adapter.complete_json(make_call())
    assert info.value.output_tokens == 1024


# --------------------------------------------------------------------------- real HTTP errors and exceptions


HTTP_ERRORS: list[tuple[int, str, type[LLMError]]] = [
    (400, "invalid_request_error", LLMBadRequestError),
    (401, "authentication_error", LLMConfigError),
    (403, "permission_error", LLMConfigError),
    (404, "not_found_error", LLMConfigError),
    (413, "request_too_large", LLMBadRequestError),
    (422, "invalid_request_error", LLMBadRequestError),
    (429, "rate_limit_error", LLMRateLimitError),
    (500, "api_error", LLMUnavailableError),
    (502, "api_error", LLMUnavailableError),
    (503, "api_error", LLMUnavailableError),
    (504, "api_error", LLMUnavailableError),
    (529, "overloaded_error", LLMUnavailableError),
]


@pytest.mark.parametrize(("status", "error_type", "expected"), HTTP_ERRORS)
def test_http_error_statuses_map_to_the_contract_and_the_sdk_never_retries(
    status: int, error_type: str, expected: type[LLMError]
) -> None:
    wire = Wire(error_reply(status, error_type, "api says no"))
    with pytest.raises(LLMError) as info:
        wire.adapter.complete_json(make_call())
    assert type(info.value) is expected
    assert len(wire.requests) == 1  # max_retries=0: the runner decides about retries, not the SDK


def test_the_retry_after_header_of_a_real_429_reaches_the_error() -> None:
    wire = Wire(error_reply(429, "rate_limit_error", "slow down", headers={"retry-after": "3"}))
    with pytest.raises(LLMRateLimitError) as info:
        wire.adapter.complete_json(make_call())
    assert info.value.retry_after_s == 3.0


@pytest.mark.parametrize(
    "failure",
    [
        httpx2.ReadTimeout("slow"),
        httpx2.ConnectTimeout("slow"),
        httpx2.WriteTimeout("slow"),
        httpx2.PoolTimeout("slow"),
    ],
    ids=lambda failure: type(failure).__name__,
)
def test_http_timeouts_are_timeout_errors(failure: Exception) -> None:
    def boom(request: httpx2.Request) -> httpx2.Response:
        raise failure

    with pytest.raises(LLMTimeoutError):
        Wire(boom).adapter.complete_json(make_call())


def test_a_lost_connection_is_unavailable() -> None:
    def boom(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route to host")

    with pytest.raises(LLMUnavailableError):
        Wire(boom).adapter.complete_json(make_call())


def test_the_runner_retries_a_real_429_once_and_then_succeeds() -> None:
    answers = iter(
        [
            httpx2.Response(
                429,
                json={"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}},
                headers={"retry-after": "2"},
            ),
            httpx2.Response(
                200,
                json={
                    "id": "msg_wire",
                    "type": "message",
                    "role": "assistant",
                    "model": HAIKU,
                    "content": [{"type": "text", "text": json.dumps(GOOD)}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 1500, "output_tokens": 200},
                },
            ),
        ]
    )
    wire = Wire(lambda request: next(answers))
    runner, sleeper = build_runner(wire.adapter)
    result = runner.run(task=LlmTask.classify, output_model=Answer, system="s", user_text="u")
    assert result.output == Answer(**GOOD)
    assert sleeper.sleeps == [2.0]
    assert len(wire.requests) == 2
    assert [usage.cost_usd_micros for usage in result.usages] == [0, 250]
