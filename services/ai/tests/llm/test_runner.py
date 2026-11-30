from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from app.llm.config import LLMSettings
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
from app.llm.factory import build_llm_runner
from app.llm.fake import (
    FakeBadJSON,
    FakeJSON,
    FakeLLMClient,
    FakeRateLimited,
    FakeRefused,
    FakeTimeout,
    FakeUnavailable,
)
from app.llm.runner import LLMResult, LLMRunner
from app.llm.types import ImageInput
from app.schemas.generated import AiErrorCode, LlmProvider, LlmTask, LlmTier
from tests.llm.helpers import (
    GOOD,
    HAIKU,
    SONNET,
    Answer,
    ScriptedClient,
    StepClock,
    build_runner,
    raw,
    usage_codes,
)

CORRECTION_TAIL = "Answer again with JSON only."
WRONG_SCHEMA = {"hand_visible": "maybe"}  # valid JSON, but not an Answer


def run(runner: LLMRunner, **kwargs: Any) -> LLMResult[Answer]:
    params: dict[str, Any] = {
        "task": LlmTask.check_beat,
        "output_model": Answer,
        "system": "sys prompt",
        "user_text": "the question",
    }
    params.update(kwargs)
    return runner.run(**params)


# --------------------------------------------------------------------------- success and usages


def test_success_returns_the_validated_model_and_one_usage_row() -> None:
    fake = FakeLLMClient(
        script={"check_beat": [FakeJSON(GOOD, input_tokens=1500, output_tokens=200)]}, served_model=HAIKU
    )
    runner, sleeper = build_runner(fake, clock=StepClock(0.25))
    result = run(runner)
    assert isinstance(result, LLMResult)
    assert isinstance(result.output, Answer)
    assert result.output == Answer(**GOOD)
    assert result.model == HAIKU
    assert sleeper.sleeps == []
    (usage,) = result.usages
    assert usage.task is LlmTask.check_beat
    assert usage.tier is LlmTier.fast
    assert usage.provider is LlmProvider.fake
    assert usage.model == HAIKU
    assert usage.attempt == 1
    assert (usage.input_tokens, usage.output_tokens) == (1500, 200)
    assert usage.latency_ms == 250
    assert usage.cost_usd_micros == 250
    assert usage.ok is True
    assert usage.error_code is None


def test_the_call_carries_the_prompt_images_and_the_full_json_schema() -> None:
    fake = FakeLLMClient(fixtures={"check_beat": GOOD})
    runner, _ = build_runner(fake)
    images = [ImageInput(data_b64="AAAA"), ImageInput(data_b64="BBBB", media_type="image/png")]
    run(runner, images=images)
    (call,) = fake.calls
    assert call.system == "sys prompt"
    assert call.user_text == "the question"
    assert call.images == tuple(images)
    assert call.json_schema == Answer.model_json_schema()
    assert call.task is LlmTask.check_beat


def test_images_default_to_none() -> None:
    fake = FakeLLMClient(fixtures={"check_beat": GOOD})
    runner, _ = build_runner(fake)
    run(runner)
    assert fake.calls[0].images == ()


def test_cost_follows_the_model_that_really_answered() -> None:
    fake = FakeLLMClient(script={"assess": [FakeJSON(GOOD, input_tokens=7180, output_tokens=900)]}, served_model=SONNET)
    runner, _ = build_runner(fake)
    result = run(runner, task=LlmTask.assess)
    assert result.usages[0].cost_usd_micros == 23360
    assert result.usages[0].model == SONNET
    assert result.usages[0].tier is LlmTier.strong


def test_an_unknown_served_model_is_billed_at_the_most_expensive_price_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeLLMClient(
        script={"assess": [FakeJSON(GOOD, input_tokens=1000, output_tokens=100)]}, served_model="claude-fallback-x"
    )
    runner, _ = build_runner(fake)
    with caplog.at_level(logging.WARNING, logger="app.llm"):
        result = run(runner, task=LlmTask.assess)
    assert result.model == "claude-fallback-x"
    assert result.usages[0].cost_usd_micros == 6000  # claude-opus-5-5: 1000 * 4 + 100 * 20
    assert any("claude-fallback-x" in record.getMessage() for record in caplog.records)


def test_latency_is_measured_with_the_monotonic_clock_once_per_attempt() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeJSON(GOOD)]})
    runner, _ = build_runner(fake, clock=StepClock(0.5))
    result = run(runner)
    assert [u.latency_ms for u in result.usages] == [500, 500]


def test_any_pydantic_model_can_be_the_output_model() -> None:
    class Other(BaseModel):
        n: int

    fake = FakeLLMClient(fixtures={"classify": {"n": 3}})
    runner, _ = build_runner(fake)
    result = runner.run(task=LlmTask.classify, output_model=Other, system="s", user_text="u")
    assert result.output == Other(n=3)


def test_runner_exposes_its_client_and_settings() -> None:
    fake = FakeLLMClient()
    runner, _ = build_runner(fake)
    assert runner.client is fake
    assert runner.settings.fast_model == HAIKU


# --------------------------------------------------------------------------- tiers, models and limits


def test_default_tier_model_and_limits_per_task() -> None:
    fake = FakeLLMClient(fixtures={"classify": GOOD, "check_beat": GOOD, "assess": GOOD})
    runner, _ = build_runner(fake)
    for task in (LlmTask.classify, LlmTask.check_beat, LlmTask.assess):
        run(runner, task=task)
    classify, check_beat, assess = fake.calls
    assert (classify.tier, classify.model, classify.max_output_tokens, classify.timeout_s) == (
        LlmTier.fast,
        HAIKU,
        2048,
        10.0,
    )
    assert (check_beat.tier, check_beat.model, check_beat.max_output_tokens, check_beat.timeout_s) == (
        LlmTier.fast,
        HAIKU,
        1024,
        10.0,
    )
    assert (assess.tier, assess.model, assess.max_output_tokens, assess.timeout_s) == (
        LlmTier.strong,
        SONNET,
        4096,
        45.0,
    )


def test_tier_argument_overrides_the_default_tier_only() -> None:
    fake = FakeLLMClient(fixtures={"assess": GOOD, "classify": GOOD})
    runner, _ = build_runner(fake)
    assess_result = run(runner, task=LlmTask.assess, tier=LlmTier.fast)
    run(runner, task=LlmTask.classify, tier=LlmTier.strong)
    assess_on_fast, classify_on_strong = fake.calls
    assert (assess_on_fast.tier, assess_on_fast.model, assess_on_fast.timeout_s) == (LlmTier.fast, HAIKU, 10.0)
    assert assess_on_fast.max_output_tokens == 4096  # the limit follows the task
    assert (classify_on_strong.tier, classify_on_strong.model, classify_on_strong.timeout_s) == (
        LlmTier.strong,
        SONNET,
        45.0,
    )
    assert classify_on_strong.max_output_tokens == 2048
    assert [u.tier for u in assess_result.usages] == [LlmTier.fast]


def test_limits_can_be_overridden_through_the_environment(tmp_path: Path) -> None:
    for task in LlmTask:
        (tmp_path / f"{task.value}.json").write_text(json.dumps(GOOD), encoding="utf-8")
    env = {
        "LLM_PROVIDER": "fake",
        "FAKE_LLM_FIXTURES": str(tmp_path),
        "LLM_TIMEOUT_FAST_S": "3",
        "LLM_TIMEOUT_STRONG_S": "30",
        "LLM_MAX_TOKENS_CLASSIFY": "300",
        "LLM_MAX_TOKENS_CHECK_BEAT": "700",
        "LLM_MAX_TOKENS_ASSESS": "9000",
    }
    runner = build_llm_runner(env)
    assert isinstance(runner.client, FakeLLMClient)
    for task in (LlmTask.classify, LlmTask.check_beat, LlmTask.assess):
        run(runner, task=task)
    seen = [(c.max_output_tokens, c.timeout_s) for c in runner.client.calls]
    assert seen == [(300, 3.0), (700, 3.0), (9000, 30.0)]


# --------------------------------------------------------------------------- bad output


def test_bad_json_then_good_is_retried_once_with_a_correction() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeBadJSON(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake)
    result = run(runner)
    assert result.output == Answer(**GOOD)
    assert [u.attempt for u in result.usages] == [1, 2]
    assert [u.ok for u in result.usages] == [False, True]
    assert [u.error_code for u in result.usages] == [AiErrorCode.llm_bad_output, None]
    assert sleeper.sleeps == []
    first, second = fake.calls
    assert first.user_text == "the question"
    assert second.user_text.startswith("the question")
    assert "Your previous answer did not match the required JSON schema: " in second.user_text
    assert second.user_text.endswith(CORRECTION_TAIL)
    assert second.system == first.system
    assert second.json_schema == first.json_schema


def test_json_that_parses_but_breaks_the_pydantic_schema_is_retried_too() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeJSON(WRONG_SCHEMA), FakeJSON(GOOD)]})
    runner, _ = build_runner(fake)
    result = run(runner)
    assert result.output == Answer(**GOOD)
    assert [u.error_code for u in result.usages] == [AiErrorCode.llm_bad_output, None]
    assert "hand_visible" in fake.calls[1].user_text  # the first validation error is quoted


def test_a_value_outside_the_pydantic_constraints_counts_as_bad_output() -> None:
    too_many = {"hand_visible": True, "finger_count": 9, "image_quality": "clear"}
    fake = FakeLLMClient(script={"check_beat": [FakeJSON(too_many), FakeJSON(too_many), FakeJSON(GOOD)]})
    runner, _ = build_runner(fake)
    with pytest.raises(LLMBadOutputError) as info:
        run(runner)
    assert len(fake.calls) == 2
    assert usage_codes(info.value) == ["llm_bad_output", "llm_bad_output"]
    assert "finger_count" in fake.calls[1].user_text


def test_json_that_is_not_an_object_is_bad_output() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeJSON([1, 2, 3]), FakeJSON("text"), FakeJSON(GOOD)]})
    runner, _ = build_runner(fake)
    with pytest.raises(LLMBadOutputError):
        run(runner)
    assert len(fake.calls) == 2


def test_two_bad_outputs_raise_with_every_usage_attached() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeBadJSON(), FakeBadJSON(), FakeJSON(GOOD)]}, served_model=HAIKU)
    runner, _ = build_runner(fake)
    with pytest.raises(LLMBadOutputError) as info:
        run(runner)
    error = info.value
    assert error.code is AiErrorCode.llm_bad_output
    assert len(fake.calls) == 2
    assert [u.attempt for u in error.usages] == [1, 2]
    assert [u.ok for u in error.usages] == [False, False]
    assert all(u.error_code is AiErrorCode.llm_bad_output for u in error.usages)
    assert [(u.input_tokens, u.output_tokens) for u in error.usages] == [(100, 20), (100, 20)]
    assert [u.cost_usd_micros for u in error.usages] == [20, 20]  # 100 * 0.1 + 20 * 0.5


def test_the_correction_quotes_the_first_error_cut_to_300_characters() -> None:
    client = ScriptedClient([LLMBadOutputError("x" * 1000), raw(GOOD)])
    runner, _ = build_runner(client)
    run(runner)
    retry_text = client.calls[1].user_text
    assert "x" * 300 in retry_text
    assert "x" * 301 not in retry_text


def test_an_adapter_reported_truncation_is_bad_output_with_one_retry_and_its_tokens_are_billed() -> None:
    truncated = LLMBadOutputError("output truncated", input_tokens=1000, output_tokens=512, served_model=HAIKU)
    client = ScriptedClient([truncated, raw(GOOD)])
    runner, _ = build_runner(client)
    result = run(runner)
    first, second = result.usages
    assert (first.ok, first.error_code) == (False, AiErrorCode.llm_bad_output)
    assert (first.input_tokens, first.output_tokens) == (1000, 512)
    assert first.cost_usd_micros == 356  # 1000 * 0.1 + 512 * 0.5
    assert second.ok is True


# --------------------------------------------------------------------------- transient errors


TRANSIENT = [
    (FakeTimeout, LLMTimeoutError, AiErrorCode.llm_timeout),
    (FakeRateLimited, LLMRateLimitError, AiErrorCode.llm_rate_limited),
    (FakeUnavailable, LLMUnavailableError, AiErrorCode.llm_unavailable),
]


@pytest.mark.parametrize(("reply", "error_cls", "code"), TRANSIENT)
def test_transient_errors_are_retried_with_backoff_then_succeed(reply: Any, error_cls: Any, code: Any) -> None:
    fake = FakeLLMClient(script={"check_beat": [reply(), reply(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake)
    result = run(runner)
    assert result.output == Answer(**GOOD)
    assert len(fake.calls) == 3
    assert sleeper.sleeps == [0.5, 1.0]
    assert [u.attempt for u in result.usages] == [1, 2, 3]
    assert [u.ok for u in result.usages] == [False, False, True]
    assert [u.error_code for u in result.usages] == [code, code, None]
    assert [(u.input_tokens, u.output_tokens, u.cost_usd_micros) for u in result.usages[:2]] == [(0, 0, 0)] * 2


@pytest.mark.parametrize(("reply", "error_cls", "code"), TRANSIENT)
def test_transient_errors_stop_after_max_retries_with_the_right_error(reply: Any, error_cls: Any, code: Any) -> None:
    fake = FakeLLMClient(script={"check_beat": [reply(), reply(), reply(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake)
    with pytest.raises(error_cls) as info:
        run(runner)
    assert type(info.value) is error_cls
    assert info.value.code is code
    assert len(fake.calls) == 3  # first try + LLM_MAX_RETRIES (2)
    assert sleeper.sleeps == [0.5, 1.0]  # no sleep after the last failure
    assert [u.attempt for u in info.value.usages] == [1, 2, 3]
    assert all(not u.ok and u.error_code is code for u in info.value.usages)


def test_max_retries_zero_means_no_second_try() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake, max_retries=0)
    with pytest.raises(LLMTimeoutError) as info:
        run(runner)
    assert len(fake.calls) == 1
    assert sleeper.sleeps == []
    assert len(info.value.usages) == 1


def test_backoff_doubles_from_half_a_second_and_is_capped_at_eight() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeUnavailable()] * 8 + [FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake, max_retries=8)
    run(runner)
    assert sleeper.sleeps == [0.5, 1.0, 2.0, 4.0, 8.0, 8.0, 8.0, 8.0]


def test_jitter_is_added_to_the_backoff_but_never_above_a_quarter_second() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeTimeout(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake, jitter=0.1)
    run(runner)
    assert sleeper.sleeps == pytest.approx([0.6, 1.1])

    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake, jitter=5.0)  # a misbehaving jitter source is clamped
    run(runner)
    assert sleeper.sleeps == [0.75]


def test_the_default_jitter_stays_within_a_quarter_second() -> None:
    slept: list[float] = []
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeTimeout(), FakeJSON(GOOD)]})
    runner = LLMRunner(fake, LLMSettings(fast_model=HAIKU, strong_model=SONNET), sleep=slept.append)
    run(runner)
    assert 0.5 <= slept[0] <= 0.75
    assert 1.0 <= slept[1] <= 1.25


def test_by_default_the_real_time_functions_are_looked_up_when_used(monkeypatch: pytest.MonkeyPatch) -> None:
    waited: list[float] = []
    ticks = iter([10.0, 10.5, 20.0, 20.25])
    # the runner module's own reference to ``time``, so no other code sees the replacement
    stand_in = SimpleNamespace(sleep=waited.append, monotonic=lambda: next(ticks))
    monkeypatch.setattr("app.llm.runner.time", stand_in)
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeJSON(GOOD)]})
    runner = LLMRunner(fake, LLMSettings(fast_model=HAIKU, strong_model=SONNET))  # no sleep= and no clock=
    result = run(runner)
    assert len(waited) == 1
    assert 0.5 <= waited[0] <= 0.75
    assert [u.latency_ms for u in result.usages] == [500, 250]


def test_retry_after_replaces_the_backoff_and_is_capped_at_eight_seconds() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeRateLimited(retry_after_s=3), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake, jitter=0.2)
    run(runner)
    assert sleeper.sleeps == [3.0]

    replies = [FakeRateLimited(retry_after_s=30), FakeRateLimited(retry_after_s=0), FakeJSON(GOOD)]
    runner, sleeper = build_runner(FakeLLMClient(script={"check_beat": replies}))
    run(runner)
    assert sleeper.sleeps == [8.0, 0.0]


def test_a_rate_limit_without_retry_after_uses_the_normal_backoff() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeRateLimited(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake)
    run(runner)
    assert sleeper.sleeps == [0.5]


def test_transient_errors_and_bad_output_have_independent_retry_budgets() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeBadJSON(), FakeUnavailable(), FakeJSON(GOOD)]})
    runner, sleeper = build_runner(fake)
    result = run(runner)
    assert [u.attempt for u in result.usages] == [1, 2, 3, 4]
    assert [u.error_code for u in result.usages] == [
        AiErrorCode.llm_timeout,
        AiErrorCode.llm_bad_output,
        AiErrorCode.llm_unavailable,
        None,
    ]
    assert sleeper.sleeps == [0.5, 1.0]
    # the correction added after the bad output is kept (once) for the attempts that follow
    assert CORRECTION_TAIL not in fake.calls[0].user_text
    assert fake.calls[2].user_text.count(CORRECTION_TAIL) == 1
    assert fake.calls[3].user_text == fake.calls[2].user_text


# --------------------------------------------------------------------------- errors that are never retried


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (LLMRefusedError("refused"), AiErrorCode.llm_refused),
        (LLMBadRequestError("bad request"), AiErrorCode.llm_bad_request),
        (LLMConfigError("no key"), AiErrorCode.llm_config),
    ],
)
def test_refusal_bad_request_and_config_errors_are_not_retried(error: LLMError, code: AiErrorCode) -> None:
    client = ScriptedClient([error, raw(GOOD)])
    runner, sleeper = build_runner(client)
    with pytest.raises(type(error)) as info:
        run(runner)
    assert info.value is error
    assert len(client.calls) == 1
    assert sleeper.sleeps == []
    (usage,) = info.value.usages
    assert (usage.attempt, usage.ok, usage.error_code) == (1, False, code)
    assert (usage.input_tokens, usage.output_tokens, usage.cost_usd_micros) == (0, 0, 0)


def test_a_refusal_bills_the_tokens_the_api_reported() -> None:
    refusal = LLMRefusedError("refused", input_tokens=7180, output_tokens=40, served_model=SONNET)
    runner, _ = build_runner(ScriptedClient([refusal]))
    with pytest.raises(LLMRefusedError) as info:
        run(runner, task=LlmTask.assess)
    (usage,) = info.value.usages
    assert (usage.input_tokens, usage.output_tokens, usage.model) == (7180, 40, SONNET)
    assert usage.cost_usd_micros == 14760  # 7180 * 2 + 40 * 10
    assert usage.tier is LlmTier.strong


def test_refusal_after_a_transient_failure_keeps_both_usages() -> None:
    runner, _ = build_runner(ScriptedClient([LLMTimeoutError("t"), LLMRefusedError("r")]))
    with pytest.raises(LLMRefusedError) as info:
        run(runner)
    assert usage_codes(info.value) == ["llm_timeout", "llm_refused"]
    assert [u.attempt for u in info.value.usages] == [1, 2]


def test_the_fake_refusal_reply_goes_through_the_runner_once() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeRefused(), FakeJSON(GOOD)]})
    runner, _ = build_runner(fake)
    with pytest.raises(LLMRefusedError):
        run(runner)
    assert len(fake.calls) == 1


def test_a_missing_fixture_is_a_config_error_with_one_usage_row() -> None:
    runner, _ = build_runner(FakeLLMClient())
    with pytest.raises(LLMConfigError) as info:
        run(runner)
    assert usage_codes(info.value) == ["llm_config"]


def test_errors_that_are_not_llm_errors_are_not_swallowed() -> None:
    runner, _ = build_runner(ScriptedClient([KeyError("a bug in a client")]))
    with pytest.raises(KeyError):
        run(runner)


# --------------------------------------------------------------------------- logging


def test_logs_have_task_tier_model_tokens_latency_and_code_but_never_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_system = "SYSTEM-PROMPT-CANARY"
    secret_text = "COMPLAINT-CANARY-0912345678"
    secret_image = "SECRETIMAGEBASE64CANARY"
    fake = FakeLLMClient(script={"check_beat": [FakeBadJSON(text="MODEL-OUTPUT-CANARY"), FakeJSON(WRONG_SCHEMA)]})
    runner, _ = build_runner(fake)
    with caplog.at_level(logging.DEBUG, logger="app"), pytest.raises(LLMBadOutputError):
        run(runner, system=secret_system, user_text=secret_text, images=[ImageInput(data_b64=secret_image)])
    text = "\n".join(record.getMessage() for record in caplog.records)
    for canary in (secret_system, secret_text, secret_image, "MODEL-OUTPUT-CANARY", "maybe"):
        assert canary not in text
    assert "task=check_beat" in text
    assert "tier=fast" in text
    assert f"model={HAIKU}" in text
    assert "error_code=llm_bad_output" in text
    assert "latency_ms=" in text
    assert "input_tokens=100" in text
    assert "output_tokens=20" in text
