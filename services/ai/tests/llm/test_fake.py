from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.llm.errors import (
    LLMConfigError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.llm.fake import (
    FakeBadJSON,
    FakeJSON,
    FakeLLMClient,
    FakeRateLimited,
    FakeRefused,
    FakeTimeout,
    FakeUnavailable,
    fake_runner,
)
from app.llm.types import ImageInput, LLMCall
from app.schemas.generated import AiErrorCode, LlmProvider, LlmTask, LlmTier
from tests.llm.helpers import GOOD, Answer


def make_call(task: LlmTask = LlmTask.classify, *, model: str = "fake-fast", user_text: str = "q") -> LLMCall:
    return LLMCall(
        task=task,
        tier=LlmTier.fast,
        model=model,
        system="sys",
        user_text=user_text,
        images=(ImageInput(data_b64="AAAA"),),
        json_schema={"type": "object"},
        max_output_tokens=100,
        timeout_s=5.0,
    )


def test_provider_is_fake() -> None:
    assert FakeLLMClient().provider is LlmProvider.fake


def test_json_reply_returns_the_text_the_tokens_and_the_requested_model() -> None:
    fake = FakeLLMClient(script={LlmTask.classify: [FakeJSON({"a": 1, "b": "é"}, input_tokens=7, output_tokens=3)]})
    response = fake.complete_json(make_call(model="fake-fast"))
    assert json.loads(response.text) == {"a": 1, "b": "é"}
    assert (response.input_tokens, response.output_tokens, response.model) == (7, 3, "fake-fast")


def test_json_reply_defaults_to_100_input_and_20_output_tokens() -> None:
    response = FakeLLMClient(script={"classify": [FakeJSON(GOOD)]}).complete_json(make_call())
    assert (response.input_tokens, response.output_tokens) == (100, 20)


def test_json_reply_accepts_a_pydantic_model() -> None:
    class Payload(BaseModel):
        n: int

    response = FakeLLMClient(script={"classify": [FakeJSON(Payload(n=4))]}).complete_json(make_call())
    assert json.loads(response.text) == {"n": 4}


def test_bad_json_reply_is_not_json_but_still_has_tokens() -> None:
    fake = FakeLLMClient(script={"classify": [FakeBadJSON(), FakeBadJSON(text="[1, 2")]})
    first = fake.complete_json(make_call())
    assert first.text == "{not json"
    assert first.input_tokens == 100
    with pytest.raises(json.JSONDecodeError):
        json.loads(first.text)
    assert fake.complete_json(make_call()).text == "[1, 2"


def test_timeout_reply_raises_the_timeout_error() -> None:
    with pytest.raises(LLMTimeoutError):
        FakeLLMClient(script={"classify": [FakeTimeout()]}).complete_json(make_call())


def test_rate_limited_reply_raises_with_and_without_retry_after() -> None:
    fake = FakeLLMClient(script={"classify": [FakeRateLimited(), FakeRateLimited(retry_after_s=2.5)]})
    with pytest.raises(LLMRateLimitError) as first:
        fake.complete_json(make_call())
    assert first.value.retry_after_s is None
    with pytest.raises(LLMRateLimitError) as second:
        fake.complete_json(make_call())
    assert second.value.retry_after_s == 2.5


def test_unavailable_reply_raises_the_unavailable_error() -> None:
    with pytest.raises(LLMUnavailableError):
        FakeLLMClient(script={"classify": [FakeUnavailable()]}).complete_json(make_call())


def test_refused_reply_raises_the_refused_error_and_can_carry_tokens() -> None:
    fake = FakeLLMClient(script={"classify": [FakeRefused(), FakeRefused(input_tokens=40, output_tokens=2)]})
    with pytest.raises(LLMRefusedError) as first:
        fake.complete_json(make_call())
    assert (first.value.input_tokens, first.value.output_tokens) == (0, 0)
    with pytest.raises(LLMRefusedError) as second:
        fake.complete_json(make_call())
    assert (second.value.input_tokens, second.value.output_tokens) == (40, 2)


def test_script_is_consumed_in_order_per_task() -> None:
    fake = FakeLLMClient(
        script={
            LlmTask.classify: [FakeJSON({"n": 1}), FakeJSON({"n": 2})],
            LlmTask.assess: [FakeJSON({"n": 10})],
        }
    )
    texts = [
        fake.complete_json(make_call(LlmTask.classify)).text,
        fake.complete_json(make_call(LlmTask.assess)).text,
        fake.complete_json(make_call(LlmTask.classify)).text,
    ]
    assert [json.loads(t)["n"] for t in texts] == [1, 10, 2]


def test_once_the_script_runs_out_the_fixture_answers_forever() -> None:
    fake = FakeLLMClient(script={"classify": [FakeTimeout()]}, fixtures={"classify": {"n": 5}})
    with pytest.raises(LLMTimeoutError):
        fake.complete_json(make_call())
    for _ in range(3):
        assert json.loads(fake.complete_json(make_call()).text) == {"n": 5}


def test_fixture_can_be_a_plain_value_or_a_model_and_is_keyed_by_task() -> None:
    fake = FakeLLMClient(fixtures={LlmTask.classify: {"n": 1}, LlmTask.assess: Answer(**GOOD)})
    assert json.loads(fake.complete_json(make_call(LlmTask.classify)).text) == {"n": 1}
    assert json.loads(fake.complete_json(make_call(LlmTask.assess)).text) == GOOD


def test_without_script_or_fixture_the_call_is_a_config_error() -> None:
    with pytest.raises(LLMConfigError, match="check_beat"):
        FakeLLMClient(fixtures={"classify": {}}).complete_json(make_call(LlmTask.check_beat))
    with pytest.raises(LLMConfigError):
        FakeLLMClient().complete_json(make_call())


def test_unknown_task_name_in_the_script_is_rejected_early() -> None:
    with pytest.raises(ValueError, match="not_a_task"):
        FakeLLMClient(script={"not_a_task": [FakeJSON({})]})
    with pytest.raises(ValueError, match="not_a_task"):
        FakeLLMClient(fixtures={"not_a_task": {}})


def test_served_model_overrides_the_model_reported_in_the_response() -> None:
    fake = FakeLLMClient(fixtures={"classify": {}}, served_model="claude-sonnet-5")
    assert fake.complete_json(make_call(model="claude-sonnet-5-5")).model == "claude-sonnet-5"


def test_every_call_is_recorded_including_the_ones_that_fail() -> None:
    fake = FakeLLMClient(script={"classify": [FakeTimeout(), FakeJSON({})]})
    first, second = make_call(user_text="one"), make_call(user_text="two")
    with pytest.raises(LLMTimeoutError):
        fake.complete_json(first)
    fake.complete_json(second)
    assert fake.calls == [first, second]
    assert fake.calls[0].images[0].data_b64 == "AAAA"


def test_from_fixture_dir_reads_one_json_file_per_task(tmp_path: Path) -> None:
    (tmp_path / "classify.json").write_text(json.dumps({"group": "physical_damage"}), encoding="utf-8")
    (tmp_path / "assess.json").write_text(json.dumps({"label": "trusted"}), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    fake = FakeLLMClient.from_fixture_dir(tmp_path)
    assert json.loads(fake.complete_json(make_call(LlmTask.classify)).text) == {"group": "physical_damage"}
    assert json.loads(fake.complete_json(make_call(LlmTask.assess)).text) == {"label": "trusted"}
    with pytest.raises(LLMConfigError, match="check_beat"):
        fake.complete_json(make_call(LlmTask.check_beat))


def test_from_fixture_dir_accepts_script_and_served_model_and_a_string_path(tmp_path: Path) -> None:
    (tmp_path / "classify.json").write_text("{}", encoding="utf-8")
    fake = FakeLLMClient.from_fixture_dir(str(tmp_path), script={"classify": [FakeTimeout()]}, served_model="m-x")
    with pytest.raises(LLMTimeoutError):
        fake.complete_json(make_call())
    assert fake.complete_json(make_call()).model == "m-x"


def test_from_fixture_dir_rejects_a_missing_directory_and_broken_json(tmp_path: Path) -> None:
    with pytest.raises(LLMConfigError, match="does-not-exist"):
        FakeLLMClient.from_fixture_dir(tmp_path / "does-not-exist")
    (tmp_path / "classify.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(LLMConfigError, match="classify.json"):
        FakeLLMClient.from_fixture_dir(tmp_path)


def test_fake_runner_never_really_sleeps_even_when_the_retries_would_ask_for_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(seconds: float) -> None:
        raise AssertionError(f"fake_runner must not wait, but it slept {seconds} s")

    # the runner module's own reference to ``time``: a real sleep, however it was reached, would land here
    monkeypatch.setattr("app.llm.runner.time", SimpleNamespace(sleep=refuse, monotonic=time.monotonic))
    script = [FakeTimeout(), FakeRateLimited(retry_after_s=8), FakeJSON(GOOD)]  # a real run would wait 0.5 + 8 s
    result = fake_runner(FakeLLMClient(script={"check_beat": script})).run(
        task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u"
    )
    assert result.output == Answer(**GOOD)
    assert [u.error_code for u in result.usages] == [AiErrorCode.llm_timeout, AiErrorCode.llm_rate_limited, None]


def test_fake_runner_can_report_the_delays_it_skipped() -> None:
    delays: list[float] = []
    script = [FakeTimeout(), FakeRateLimited(retry_after_s=8), FakeJSON(GOOD)]
    fake_runner(FakeLLMClient(script={"check_beat": script}), sleep=delays.append).run(
        task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u"
    )
    assert len(delays) == 2
    assert 0.5 <= delays[0] <= 0.75
    assert delays[1] == 8.0


def test_fake_runner_prices_everything_at_zero_with_the_fake_models() -> None:
    fake = FakeLLMClient(script={"check_beat": [FakeTimeout(), FakeJSON(GOOD, input_tokens=5000, output_tokens=900)]})
    result = fake_runner(fake).run(task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u")
    assert result.output == Answer(**GOOD)
    assert [u.cost_usd_micros for u in result.usages] == [0, 0]
    assert result.model == "fake-fast"
    assert [u.provider for u in result.usages] == [LlmProvider.fake, LlmProvider.fake]
