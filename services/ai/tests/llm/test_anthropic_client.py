from __future__ import annotations

import copy
import json
import logging
from datetime import UTC, datetime
from typing import Any

import anthropic
import pytest

from app.llm.anthropic_client import (
    ANTHROPIC_API_BASE_URL,
    BETA_SERVER_SIDE_FALLBACK,
    AnthropicClient,
    parse_retry_after,
    translate_sdk_error,
)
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
from app.llm.types import ImageInput, LLMCall, RawLLMResponse
from app.schemas.generated import AiErrorCode, LlmProvider, LlmTask, LlmTier
from tests.llm.fake_sdk import (
    AMBIENT_SDK_ENVIRONMENT,
    REQUEST,
    FakeSDK,
    message,
    response,
    status_error,
    with_mock_transport,
)
from tests.llm.helpers import GOOD, HAIKU, SONNET, Answer, build_runner

SCHEMA = Answer.model_json_schema()
IMAGES = (ImageInput(data_b64="AAAA"), ImageInput(data_b64="BBBB", media_type="image/png"))
GOOD_JSON = json.dumps(GOOD)


def adapter(sdk: FakeSDK, **options: Any) -> AnthropicClient:
    return AnthropicClient(client=sdk, **options)  # type: ignore[arg-type]  # FakeSDK quacks like the SDK client


def make_call(
    tier: LlmTier = LlmTier.fast,
    *,
    task: LlmTask | None = None,
    images: tuple[ImageInput, ...] = IMAGES,
    timeout_s: float | None = None,
) -> LLMCall:
    fast = tier is LlmTier.fast
    return LLMCall(
        task=task or (LlmTask.check_beat if fast else LlmTask.assess),
        tier=tier,
        model=HAIKU if fast else SONNET,
        system="system prompt",
        user_text="the question",
        images=images,
        json_schema=SCHEMA,
        max_output_tokens=1024 if fast else 4096,
        timeout_s=timeout_s or (10.0 if fast else 45.0),
    )


def send(call: LLMCall, outcome: Any = None, **client_options: Any) -> tuple[FakeSDK, RawLLMResponse]:
    sdk = FakeSDK([outcome if outcome is not None else message()])
    return sdk, adapter(sdk, **client_options).complete_json(call)


def fail(call: LLMCall, outcome: Any, **client_options: Any) -> LLMError:
    sdk = FakeSDK([outcome])
    with pytest.raises(LLMError) as info:
        adapter(sdk, **client_options).complete_json(call)
    return info.value


# --------------------------------------------------------------------------- request parameters


def test_the_provider_is_anthropic() -> None:
    assert adapter(FakeSDK([])).provider is LlmProvider.anthropic


def test_fast_request_has_exactly_the_documented_parameters() -> None:
    sdk, _ = send(make_call(LlmTier.fast))
    (sent,) = sdk.calls
    assert sent.endpoint == "messages.create"
    kwargs = sent.kwargs
    assert kwargs["model"] == HAIKU
    assert kwargs["max_tokens"] == 1024
    assert kwargs["system"] == "system prompt"
    assert kwargs["thinking"] == {"type": "disabled"}
    assert kwargs["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": to_provider_schema(SCHEMA)},
    }
    # nothing else is sent: no temperature, top_p, top_k, tool_choice, tools, extra_body...
    assert set(kwargs) == {"model", "max_tokens", "system", "messages", "output_config", "thinking"}


def test_strong_request_keeps_thinking_adaptive_by_not_sending_the_parameter() -> None:
    sdk, _ = send(make_call(LlmTier.strong))
    (sent,) = sdk.calls
    assert sent.kwargs["model"] == SONNET
    assert sent.kwargs["max_tokens"] == 4096
    assert sent.kwargs["output_config"]["effort"] == "low"
    assert "thinking" not in sent.kwargs
    assert set(sent.kwargs) == {"model", "max_tokens", "system", "messages", "output_config"}


def test_effort_follows_the_tier() -> None:
    fast_sdk, _ = send(make_call(LlmTier.fast), fast_effort="medium", strong_effort="max")
    strong_sdk, _ = send(make_call(LlmTier.strong), fast_effort="medium", strong_effort="max")
    assert fast_sdk.calls[0].kwargs["output_config"]["effort"] == "medium"
    assert strong_sdk.calls[0].kwargs["output_config"]["effort"] == "max"


def test_images_come_before_the_text_block_in_a_single_user_message() -> None:
    sdk, _ = send(make_call())
    assert sdk.calls[0].kwargs["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "BBBB"}},
                {"type": "text", "text": "the question"},
            ],
        }
    ]


def test_a_request_without_images_has_just_the_text_block() -> None:
    sdk, _ = send(make_call(images=()))
    assert sdk.calls[0].kwargs["messages"] == [{"role": "user", "content": [{"type": "text", "text": "the question"}]}]


def test_the_schema_sent_is_the_cleaned_copy_and_the_callers_schema_is_untouched() -> None:
    call = make_call()
    before = copy.deepcopy(call.json_schema)
    sdk, _ = send(call)
    assert call.json_schema == before
    sent_schema = sdk.calls[0].kwargs["output_config"]["format"]["schema"]
    assert sent_schema is not call.json_schema
    assert sent_schema["additionalProperties"] is False
    assert "maximum" not in sent_schema["properties"]["finger_count"]
    assert "title" not in sent_schema


def test_timeout_is_set_through_with_options_and_create_runs_on_that_copy() -> None:
    sdk, _ = send(make_call(LlmTier.fast, timeout_s=7.5))
    assert sdk.scopes == [{"timeout": 7.5}]
    assert sdk.calls[0].options == {"timeout": 7.5}


@pytest.mark.parametrize("forbidden", ["temperature", "top_p", "top_k", "tool_choice", "tools", "extra_body"])
@pytest.mark.parametrize("tier", [LlmTier.fast, LlmTier.strong])
@pytest.mark.parametrize("fallbacks", ["off", "default"])
def test_sampling_and_tool_parameters_are_never_sent(forbidden: str, tier: LlmTier, fallbacks: str) -> None:
    sdk, _ = send(make_call(tier), message(beta=True), strong_fallbacks=fallbacks)
    assert forbidden not in sdk.calls[0].kwargs


# --------------------------------------------------------------------------- server-side fallbacks


def test_fallbacks_are_off_by_default_for_both_tiers() -> None:
    for tier in (LlmTier.fast, LlmTier.strong):
        sdk, _ = send(make_call(tier))
        assert sdk.calls[0].endpoint == "messages.create"
        assert "betas" not in sdk.calls[0].kwargs
        assert "fallbacks" not in sdk.calls[0].kwargs


def test_default_fallbacks_send_the_strong_tier_through_the_beta_endpoint() -> None:
    call = make_call(LlmTier.strong)
    plain_sdk, _ = send(call)
    beta_sdk, raw = send(call, message(beta=True, model="claude-sonnet-5"), strong_fallbacks="default")
    (sent,) = beta_sdk.calls
    assert sent.endpoint == "beta.messages.create"
    assert sent.kwargs["betas"] == ["server-side-fallback-2026-07-01"] == [BETA_SERVER_SIDE_FALLBACK]
    assert sent.kwargs["fallbacks"] == "default"
    assert {k: v for k, v in sent.kwargs.items() if k not in ("betas", "fallbacks")} == plain_sdk.calls[0].kwargs
    assert sent.options == {"timeout": 45.0}
    assert raw.model == "claude-sonnet-5"  # the model that actually answered is reported


def test_fast_tier_never_uses_fallbacks_even_when_enabled() -> None:
    sdk, _ = send(make_call(LlmTier.fast), strong_fallbacks="default")
    assert sdk.calls[0].endpoint == "messages.create"
    assert "fallbacks" not in sdk.calls[0].kwargs


def test_a_refusal_through_the_beta_endpoint_is_still_a_refusal() -> None:
    refused = message(text=None, stop_reason="refusal", beta=True)
    error = fail(make_call(LlmTier.strong), refused, strong_fallbacks="default")
    assert isinstance(error, LLMRefusedError)


# --------------------------------------------------------------------------- responses


def test_a_normal_response_gives_text_tokens_and_the_answering_model() -> None:
    _, raw = send(make_call(), message('{"x": 1}', input_tokens=1234, output_tokens=56, model="claude-haiku-5-5"))
    assert raw == RawLLMResponse(text='{"x": 1}', input_tokens=1234, output_tokens=56, model="claude-haiku-5-5")


def test_the_first_text_block_is_used_after_thinking_blocks() -> None:
    _, raw = send(make_call(LlmTier.strong), message('{"y": 2}', thinking=True))
    assert raw.text == '{"y": 2}'


def test_refusal_stop_reason_is_a_refusal_that_keeps_the_billed_tokens() -> None:
    error = fail(make_call(), message(text=None, stop_reason="refusal", input_tokens=900, output_tokens=3))
    assert isinstance(error, LLMRefusedError)
    assert error.code is AiErrorCode.llm_refused
    assert (error.input_tokens, error.output_tokens, error.served_model) == (900, 3, "claude-haiku-5-5")


def test_refusal_is_checked_before_the_content_is_read() -> None:
    error = fail(make_call(), message('{"looks": "fine"}', stop_reason="refusal"))
    assert isinstance(error, LLMRefusedError)


@pytest.mark.parametrize("stop_reason", ["max_tokens", "model_context_window_exceeded"])
def test_a_truncated_answer_is_bad_output_that_keeps_the_billed_tokens(stop_reason: str) -> None:
    truncated = message('{"hand_visible": tr', stop_reason=stop_reason, input_tokens=800, output_tokens=1024)
    error = fail(make_call(), truncated)
    assert isinstance(error, LLMBadOutputError)
    assert error.code is AiErrorCode.llm_bad_output
    assert (error.input_tokens, error.output_tokens, error.served_model) == (800, 1024, "claude-haiku-5-5")


def test_a_response_without_a_text_block_is_bad_output() -> None:
    error = fail(make_call(LlmTier.strong), message(text=None, thinking=True))
    assert isinstance(error, LLMBadOutputError)
    assert error.input_tokens == 1500


# --------------------------------------------------------------------------- SDK error translation


SDK_ERRORS: list[tuple[Exception, type[LLMError]]] = [
    (anthropic.APITimeoutError(request=REQUEST), LLMTimeoutError),
    (anthropic.APIConnectionError(request=REQUEST), LLMUnavailableError),
    (status_error(anthropic.RateLimitError, 429, error_type="rate_limit_error"), LLMRateLimitError),
    (status_error(anthropic.AuthenticationError, 401, error_type="authentication_error"), LLMConfigError),
    (status_error(anthropic.PermissionDeniedError, 403, error_type="permission_error"), LLMConfigError),
    (status_error(anthropic.NotFoundError, 404, error_type="not_found_error"), LLMConfigError),
    (status_error(anthropic.BadRequestError, 400), LLMBadRequestError),
    (status_error(anthropic.InternalServerError, 500, error_type="api_error"), LLMUnavailableError),
    (status_error(anthropic.ServiceUnavailableError, 503, error_type="api_error"), LLMUnavailableError),
    (status_error(anthropic.DeadlineExceededError, 504, error_type="api_error"), LLMUnavailableError),
    (status_error(anthropic.OverloadedError, 529, error_type="overloaded_error"), LLMUnavailableError),
    (status_error(anthropic.APIStatusError, 502, error_type="api_error"), LLMUnavailableError),
    (status_error(anthropic.UnprocessableEntityError, 422), LLMBadRequestError),
    (status_error(anthropic.ConflictError, 409), LLMBadRequestError),
    (status_error(anthropic.RequestTooLargeError, 413, error_type="request_too_large"), LLMBadRequestError),
    (status_error(anthropic.APIStatusError, 418), LLMBadRequestError),
    (anthropic.APIResponseValidationError(response(200), body=None), LLMUnavailableError),
]


@pytest.mark.parametrize(
    ("sdk_error", "expected"), SDK_ERRORS, ids=[type(e).__name__ + str(i) for i, (e, _) in enumerate(SDK_ERRORS)]
)
def test_sdk_errors_map_to_the_contract_table(sdk_error: Exception, expected: type[LLMError]) -> None:
    error = fail(make_call(), sdk_error)
    assert type(error) is expected
    assert error.__cause__ is sdk_error
    assert error.usages == []  # the runner, not the adapter, builds usage rows
    assert type(translate_sdk_error(sdk_error)) is expected


def test_the_timeout_error_is_checked_before_the_connection_error_it_inherits_from() -> None:
    assert issubclass(anthropic.APITimeoutError, anthropic.APIConnectionError)
    assert type(translate_sdk_error(anthropic.APITimeoutError(request=REQUEST))) is LLMTimeoutError


def test_rate_limit_error_carries_the_retry_after_header() -> None:
    error = fail(make_call(), status_error(anthropic.RateLimitError, 429, headers={"retry-after": "3"}))
    assert isinstance(error, LLMRateLimitError)
    assert error.retry_after_s == 3.0


def test_rate_limit_error_without_the_header_has_no_retry_after() -> None:
    error = fail(make_call(), status_error(anthropic.RateLimitError, 429))
    assert isinstance(error, LLMRateLimitError)
    assert error.retry_after_s is None


@pytest.mark.parametrize(
    ("header", "seconds"),
    [
        ("3", 3.0),
        ("0.5", 0.5),
        (" 7 ", 7.0),
        ("0", 0.0),
        ("-5", 0.0),
        ("", None),
        (None, None),
        ("soon", None),
        ("nan", None),
        ("inf", None),
    ],
)
def test_parse_retry_after_numbers(header: str | None, seconds: float | None) -> None:
    assert parse_retry_after(header) == seconds


def test_parse_retry_after_http_date() -> None:
    now = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)
    assert parse_retry_after("Sun, 29 Nov 2026 12:00:07 GMT", now=now) == 7.0
    assert parse_retry_after("Sun, 29 Nov 2026 11:00:00 GMT", now=now) == 0.0
    assert parse_retry_after("Someday, whenever", now=now) is None


def test_bad_request_message_includes_the_api_text_cut_to_200_characters() -> None:
    error = fail(make_call(), status_error(anthropic.BadRequestError, 400, message_text="temperature: not supported"))
    assert "400" in str(error)
    assert "temperature: not supported" in str(error)
    long = fail(make_call(), status_error(anthropic.BadRequestError, 400, message_text="y" * 1000))
    assert "y" * 200 in str(long)
    assert "y" * 201 not in str(long)


def test_config_errors_show_the_api_text_but_server_errors_do_not_echo_bodies() -> None:
    config = fail(make_call(), status_error(anthropic.AuthenticationError, 401, message_text="invalid x-api-key"))
    assert "401" in str(config)
    assert "invalid x-api-key" in str(config)
    server = fail(make_call(), status_error(anthropic.InternalServerError, 500, message_text="BODY-CANARY"))
    assert "500" in str(server)
    assert "BODY-CANARY" not in str(server)


def test_errors_that_do_not_come_from_the_sdk_are_not_translated() -> None:
    with pytest.raises(KeyError):
        adapter(FakeSDK([KeyError("a bug")])).complete_json(make_call())


def test_the_adapter_itself_writes_no_log_lines_with_a_fake_sdk(caplog: pytest.LogCaptureFixture) -> None:
    # what the real SDK logs, and that none of it carries content, is tested in test_sdk_isolation.py
    with caplog.at_level(logging.DEBUG):
        send(make_call())
        fail(make_call(), status_error(anthropic.BadRequestError, 400))
    assert [r.getMessage() for r in caplog.records if r.name == "app" or r.name.startswith("app.")] == []


# --------------------------------------------------------------------------- construction


@pytest.mark.parametrize("key", [None, "", "   "])
def test_without_a_key_or_a_client_construction_is_a_config_error(key: str | None) -> None:
    with pytest.raises(LLMConfigError):
        AnthropicClient(api_key=key)


def test_the_real_sdk_client_gets_the_given_key_no_sdk_retries_and_the_public_endpoint() -> None:
    sdk = AnthropicClient("dummy-key-test-key").sdk
    assert isinstance(sdk, anthropic.Anthropic)
    assert sdk.api_key == "dummy-key-test-key"
    assert sdk.max_retries == 0
    assert str(sdk.base_url).rstrip("/") == ANTHROPIC_API_BASE_URL == "https://api.anthropic.com"


def test_ambient_sdk_environment_variables_do_not_redirect_or_re_key_the_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in AMBIENT_SDK_ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    sdk = AnthropicClient("dummy-key-test-key").sdk
    assert sdk.api_key == "dummy-key-test-key"
    assert sdk.auth_token is None
    assert str(sdk.base_url).rstrip("/") == "https://api.anthropic.com"
    scoped = sdk.with_options(timeout=5.0)  # the per-call copy keeps the same settings
    assert (scoped.api_key, scoped.auth_token, scoped.max_retries) == ("dummy-key-test-key", None, 0)
    assert str(scoped.base_url).rstrip("/") == "https://api.anthropic.com"
    # and the request that really goes out, caught by a mocked HTTP layer
    mocked, seen = with_mock_transport(sdk)
    AnthropicClient(client=mocked).complete_json(make_call())
    (request,) = seen
    assert request.url.host == "api.anthropic.com"
    assert request.headers["x-api-key"] == "dummy-key-test-key"
    assert "authorization" not in request.headers
    assert "AMBIENT" not in str(request.url) + str(dict(request.headers))


def test_the_sdks_own_tracing_is_off_whatever_the_environment_says(monkeypatch: pytest.MonkeyPatch) -> None:
    # one of these variables would copy prompts, complaints and images into trace spans
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY", "true")
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE", "content")
    monkeypatch.setenv("ANTHROPIC_OPEN_TELEMETRY_PROPAGATION", "true")
    sdk = AnthropicClient("dummy-key-test-key").sdk
    assert sdk.open_telemetry["traces"]["enabled"] is False
    assert sdk.open_telemetry["propagation"] is False
    scoped = sdk.with_options(timeout=5.0)  # the per-call copy is traced no more than the client
    assert scoped.open_telemetry["traces"]["enabled"] is False
    assert scoped.open_telemetry["propagation"] is False


def test_an_injected_client_is_used_as_is() -> None:
    sdk = FakeSDK([])
    assert adapter(sdk).sdk is sdk


# --------------------------------------------------------------------------- what the smoke script prints


def test_describe_request_reports_the_options_that_are_sent() -> None:
    client = adapter(FakeSDK([]), fast_effort="low", strong_effort="high")
    assert client.describe_request(make_call(LlmTier.fast)) == {
        "endpoint": "messages.create",
        "model": HAIKU,
        "max_tokens": 1024,
        "effort": "low",
        "thinking": "disabled",
        "betas": [],
        "fallbacks": "off",
        "timeout_s": 10.0,
        "images": 2,
    }
    strong = client.describe_request(make_call(LlmTier.strong))
    assert strong["effort"] == "high"
    assert strong["thinking"] == "adaptive (parameter not sent)"
    assert strong["fallbacks"] == "off"

    with_fallbacks = adapter(FakeSDK([]), strong_fallbacks="default")
    described = with_fallbacks.describe_request(make_call(LlmTier.strong))
    assert described["endpoint"] == "beta.messages.create"
    assert described["betas"] == ["server-side-fallback-2026-07-01"]
    assert described["fallbacks"] == "default"
    assert with_fallbacks.describe_request(make_call(LlmTier.fast))["fallbacks"] == "off"


# --------------------------------------------------------------------------- together with the runner


def test_runner_retries_a_429_after_the_retry_after_delay_and_prices_by_the_answering_model() -> None:
    sdk = FakeSDK(
        [
            status_error(anthropic.RateLimitError, 429, headers={"retry-after": "2"}, error_type="rate_limit_error"),
            message(
                '{"hand_visible": true, "finger_count": 2, "image_quality": "clear"}',
                input_tokens=7180,
                output_tokens=900,
                model="claude-sonnet-5-5",
            ),
        ]
    )
    runner, sleeper = build_runner(adapter(sdk))
    result = runner.run(task=LlmTask.assess, output_model=Answer, system="s", user_text="u")
    assert result.output == Answer(hand_visible=True, finger_count=2, image_quality="clear")
    assert sleeper.sleeps == [2.0]
    assert [u.provider for u in result.usages] == [LlmProvider.anthropic] * 2
    assert [u.error_code for u in result.usages] == [AiErrorCode.llm_rate_limited, None]
    assert [u.cost_usd_micros for u in result.usages] == [0, 23360]
    assert [c.options for c in sdk.calls] == [{"timeout": 45.0}, {"timeout": 45.0}]


def test_runner_gives_up_on_repeated_timeouts_and_keeps_every_attempt() -> None:
    sdk = FakeSDK([anthropic.APITimeoutError(request=REQUEST) for _ in range(3)])
    runner, sleeper = build_runner(adapter(sdk))
    with pytest.raises(LLMTimeoutError) as info:
        runner.run(task=LlmTask.classify, output_model=Answer, system="s", user_text="u")
    assert [u.attempt for u in info.value.usages] == [1, 2, 3]
    assert sleeper.sleeps == [0.5, 1.0]
    assert len(sdk.calls) == 3


def test_runner_does_not_retry_a_bad_request() -> None:
    sdk = FakeSDK([status_error(anthropic.BadRequestError, 400), message(GOOD_JSON)])
    runner, _ = build_runner(adapter(sdk))
    with pytest.raises(LLMBadRequestError):
        runner.run(task=LlmTask.classify, output_model=Answer, system="s", user_text="u")
    assert len(sdk.calls) == 1


def test_runner_does_not_retry_a_refusal_and_bills_its_tokens() -> None:
    refused = message(text=None, stop_reason="refusal", input_tokens=2000, output_tokens=5)
    sdk = FakeSDK([refused, message(GOOD_JSON)])
    runner, _ = build_runner(adapter(sdk))
    with pytest.raises(LLMRefusedError) as info:
        runner.run(task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u")
    assert len(sdk.calls) == 1
    (usage,) = info.value.usages
    assert (usage.input_tokens, usage.output_tokens) == (2000, 5)
    assert usage.cost_usd_micros == 203  # ceil(2000 * 0.1 + 5 * 0.5) = ceil(202.5)
