from __future__ import annotations

import json
from pathlib import Path

import anthropic
import pytest

from app.llm.anthropic_client import AnthropicClient
from app.llm.errors import LLMConfigError
from app.llm.factory import build_llm_runner
from app.llm.fake import FakeLLMClient
from app.llm.runner import LLMRunner
from app.schemas.generated import LlmProvider, LlmTask
from tests.llm.helpers import GOOD, HAIKU, SONNET, Answer

ANTHROPIC_ENV = {
    "LLM_PROVIDER": "anthropic",
    "LLM_FAST_MODEL": HAIKU,
    "LLM_STRONG_MODEL": SONNET,
    "TK_ANTHROPIC_API_KEY": "dummy-key-test-TK",
}


def anthropic_client(runner: LLMRunner) -> AnthropicClient:
    assert isinstance(runner.client, AnthropicClient)
    return runner.client


# --------------------------------------------------------------------------- provider selection


def test_missing_provider_is_a_config_error() -> None:
    with pytest.raises(LLMConfigError, match="LLM_PROVIDER"):
        build_llm_runner({})
    with pytest.raises(LLMConfigError, match="LLM_PROVIDER"):
        build_llm_runner({"LLM_PROVIDER": "  "})


def test_unknown_provider_is_a_config_error() -> None:
    with pytest.raises(LLMConfigError, match="bedrock"):
        build_llm_runner({"LLM_PROVIDER": "bedrock"})


def test_openai_compat_is_not_implemented() -> None:
    with pytest.raises(LLMConfigError, match="openai_compat"):
        build_llm_runner({"LLM_PROVIDER": "openai_compat", "LLM_FAST_MODEL": "x", "LLM_STRONG_MODEL": "y"})


def test_the_provider_argument_beats_the_environment() -> None:
    runner = build_llm_runner({"LLM_PROVIDER": "anthropic"}, provider="fake")
    assert isinstance(runner.client, FakeLLMClient)
    runner = build_llm_runner({}, provider="fake")
    assert runner.client.provider is LlmProvider.fake


def test_with_no_env_argument_the_process_environment_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_MAX_RETRIES", "5")
    assert build_llm_runner().settings.max_retries == 5


# --------------------------------------------------------------------------- fake provider


def test_fake_needs_no_model_variables_and_defaults_to_free_fake_models() -> None:
    runner = build_llm_runner({"LLM_PROVIDER": "fake"})
    assert isinstance(runner.client, FakeLLMClient)
    assert (runner.settings.fast_model, runner.settings.strong_model) == ("fake-fast", "fake-strong")


def test_fake_runner_from_the_factory_costs_nothing(tmp_path: Path) -> None:
    (tmp_path / "classify.json").write_text(json.dumps(GOOD), encoding="utf-8")
    runner = build_llm_runner({"LLM_PROVIDER": "fake", "FAKE_LLM_FIXTURES": str(tmp_path)})
    result = runner.run(task=LlmTask.classify, output_model=Answer, system="s", user_text="u")
    assert result.output == Answer(**GOOD)
    assert result.model == "fake-fast"
    assert result.usages[0].cost_usd_micros == 0
    assert result.usages[0].provider is LlmProvider.fake


def test_fake_without_fixtures_reports_missing_ones_at_call_time() -> None:
    runner = build_llm_runner({"LLM_PROVIDER": "fake"})
    with pytest.raises(LLMConfigError, match="classify"):
        runner.run(task=LlmTask.classify, output_model=Answer, system="s", user_text="u")


def test_fake_fixture_directory_must_exist(tmp_path: Path) -> None:
    with pytest.raises(LLMConfigError, match="nowhere"):
        build_llm_runner({"LLM_PROVIDER": "fake", "FAKE_LLM_FIXTURES": str(tmp_path / "nowhere")})


def test_fake_provider_never_looks_at_keys() -> None:
    runner = build_llm_runner({"LLM_PROVIDER": "fake", "TK_ANTHROPIC_API_KEY": "dummy-key-should-be-ignored"})
    assert isinstance(runner.client, FakeLLMClient)


def test_a_fake_runner_with_a_model_that_has_no_price_is_a_config_error() -> None:
    with pytest.raises(LLMConfigError, match="claude-unpriced"):
        build_llm_runner({"LLM_PROVIDER": "fake", "LLM_FAST_MODEL": "claude-unpriced"})


# --------------------------------------------------------------------------- anthropic provider


def test_anthropic_runner_takes_its_key_from_tk_anthropic_api_key() -> None:
    runner = build_llm_runner(ANTHROPIC_ENV)
    sdk = anthropic_client(runner).sdk
    assert isinstance(sdk, anthropic.Anthropic)
    assert sdk.api_key == "dummy-key-test-TK"
    assert sdk.max_retries == 0
    assert (runner.settings.fast_model, runner.settings.strong_model) == (HAIKU, SONNET)
    assert runner.client.provider is LlmProvider.anthropic


def test_the_api_key_argument_wins_over_the_environment() -> None:
    runner = build_llm_runner(ANTHROPIC_ENV, api_key="dummy-key-from-ssm")
    assert anthropic_client(runner).sdk.api_key == "dummy-key-from-ssm"
    env = {k: v for k, v in ANTHROPIC_ENV.items() if k != "TK_ANTHROPIC_API_KEY"}
    assert anthropic_client(build_llm_runner(env, api_key="dummy-key-from-ssm")).sdk.api_key == "dummy-key-from-ssm"


def test_the_sdks_default_key_variable_is_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key-ambient-WRONG")
    # present together with the project key: the project key is used
    runner = build_llm_runner({**ANTHROPIC_ENV, "ANTHROPIC_API_KEY": "dummy-key-in-mapping-WRONG"})
    assert anthropic_client(runner).sdk.api_key == "dummy-key-test-TK"
    # absent project key: a config error, and the ambient value is neither used nor echoed
    env = {k: v for k, v in ANTHROPIC_ENV.items() if k != "TK_ANTHROPIC_API_KEY"}
    with pytest.raises(LLMConfigError, match="TK_ANTHROPIC_API_KEY") as info:
        build_llm_runner(env)
    assert "ambient-WRONG" not in str(info.value)
    # same when the factory reads the process environment itself
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_FAST_MODEL", HAIKU)
    monkeypatch.setenv("LLM_STRONG_MODEL", SONNET)
    monkeypatch.delenv("TK_ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMConfigError, match="TK_ANTHROPIC_API_KEY"):
        build_llm_runner()


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_key_counts_as_missing(blank: str) -> None:
    with pytest.raises(LLMConfigError, match="TK_ANTHROPIC_API_KEY"):
        build_llm_runner({**ANTHROPIC_ENV, "TK_ANTHROPIC_API_KEY": blank})


def test_missing_key_and_models_are_all_reported_at_once() -> None:
    with pytest.raises(LLMConfigError) as info:
        build_llm_runner({"LLM_PROVIDER": "anthropic"})
    message = str(info.value)
    assert "TK_ANTHROPIC_API_KEY" in message
    assert "LLM_FAST_MODEL" in message
    assert "LLM_STRONG_MODEL" in message


def test_models_have_no_default_for_the_anthropic_provider() -> None:
    env = {k: v for k, v in ANTHROPIC_ENV.items() if k != "LLM_STRONG_MODEL"}
    with pytest.raises(LLMConfigError, match="LLM_STRONG_MODEL"):
        build_llm_runner(env)


def test_the_error_never_contains_the_key_that_was_given() -> None:
    env = {**ANTHROPIC_ENV, "LLM_FAST_MODEL": "unpriced-model", "LLM_MAX_RETRIES": "x"}
    with pytest.raises(LLMConfigError) as info:
        build_llm_runner(env)
    assert "dummy-key-test-TK" not in str(info.value)


def test_a_configured_model_without_a_price_fails_when_the_runner_is_built() -> None:
    with pytest.raises(LLMConfigError, match="claude-unpriced"):
        build_llm_runner({**ANTHROPIC_ENV, "LLM_STRONG_MODEL": "claude-unpriced"})


def test_prices_json_can_price_a_new_model_and_override_a_known_one() -> None:
    env = {
        **ANTHROPIC_ENV,
        "LLM_STRONG_MODEL": "claude-new-model",
        "LLM_PRICES_JSON": json.dumps(
            {"claude-new-model": {"input": 3, "output": 15}, "claude-haiku-5-5": {"input": 1, "output": 1}}
        ),
    }
    runner = build_llm_runner(env)
    assert runner.settings.strong_model == "claude-new-model"
    assert runner.prices.cost_usd_micros("claude-new-model", 1000, 100) == 3000 + 1500
    assert runner.prices.cost_usd_micros(HAIKU, 1000, 1000) == 2000


def test_invalid_prices_json_is_a_config_error() -> None:
    with pytest.raises(LLMConfigError, match="LLM_PRICES_JSON"):
        build_llm_runner({**ANTHROPIC_ENV, "LLM_PRICES_JSON": "{nope"})


def test_effort_fallbacks_and_limits_flow_into_the_adapter_and_the_runner() -> None:
    env = {
        **ANTHROPIC_ENV,
        "LLM_FAST_EFFORT": "medium",
        "LLM_STRONG_EFFORT": "high",
        "LLM_STRONG_FALLBACKS": "default",
        "LLM_MAX_RETRIES": "4",
        "LLM_TIMEOUT_FAST_S": "6",
    }
    runner = build_llm_runner(env)
    client = anthropic_client(runner)
    fast = client.describe_request(
        runner.build_call(task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u")
    )
    strong = client.describe_request(
        runner.build_call(task=LlmTask.assess, output_model=Answer, system="s", user_text="u")
    )
    assert (fast["effort"], fast["fallbacks"], fast["timeout_s"]) == ("medium", "off", 6.0)
    assert (strong["effort"], strong["fallbacks"], strong["endpoint"]) == ("high", "default", "beta.messages.create")
    assert runner.settings.max_retries == 4


def test_building_a_runner_does_not_touch_the_network() -> None:
    # tests/conftest.py makes any socket use raise, so building the real SDK client must not need the network
    runner = build_llm_runner(ANTHROPIC_ENV)
    assert isinstance(runner.client, AnthropicClient)
    assert isinstance(runner.client.sdk, anthropic.Anthropic)
