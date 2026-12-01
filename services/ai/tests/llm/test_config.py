from __future__ import annotations

import pytest

from app.llm.config import DEFAULT_TIER_BY_TASK, LLMSettings, env_str, load_settings
from app.llm.errors import LLMConfigError
from app.schemas.generated import LlmTask, LlmTier

MODELS = {"LLM_FAST_MODEL": "claude-haiku-5-5", "LLM_STRONG_MODEL": "claude-sonnet-5-5"}


def test_defaults_match_the_contract() -> None:
    settings = load_settings(MODELS)
    assert settings == LLMSettings(
        fast_model="claude-haiku-5-5",
        strong_model="claude-sonnet-5-5",
        fast_effort="low",
        strong_effort="low",
        strong_fallbacks="off",
        timeout_fast_s=10.0,
        timeout_strong_s=45.0,
        max_retries=2,
        max_tokens_classify=2048,
        max_tokens_check_beat=1024,
        max_tokens_assess=4096,
    )


def test_every_variable_can_be_overridden() -> None:
    env = {
        **MODELS,
        "LLM_FAST_EFFORT": "medium",
        "LLM_STRONG_EFFORT": "max",
        "LLM_STRONG_FALLBACKS": "default",
        "LLM_TIMEOUT_FAST_S": "7.5",
        "LLM_TIMEOUT_STRONG_S": "60",
        "LLM_MAX_RETRIES": "0",
        "LLM_MAX_TOKENS_CLASSIFY": "300",
        "LLM_MAX_TOKENS_CHECK_BEAT": "700",
        "LLM_MAX_TOKENS_ASSESS": "9000",
    }
    settings = load_settings(env)
    assert settings.fast_effort == "medium"
    assert settings.strong_effort == "max"
    assert settings.strong_fallbacks == "default"
    assert settings.timeout_fast_s == 7.5
    assert settings.timeout_strong_s == 60.0
    assert settings.max_retries == 0
    assert (settings.max_tokens_classify, settings.max_tokens_check_beat, settings.max_tokens_assess) == (
        300,
        700,
        9000,
    )


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max"])
def test_all_documented_effort_levels_are_accepted(effort: str) -> None:
    assert load_settings({**MODELS, "LLM_FAST_EFFORT": effort}).fast_effort == effort


def test_blank_values_count_as_unset() -> None:
    env = {**MODELS, "LLM_MAX_RETRIES": "", "LLM_FAST_EFFORT": "  ", "LLM_TIMEOUT_FAST_S": ""}
    settings = load_settings(env)
    assert settings.max_retries == 2
    assert settings.fast_effort == "low"
    assert settings.timeout_fast_s == 10.0


def test_env_str_strips_and_returns_none_for_blank() -> None:
    assert env_str({"A": "  x "}, "A") == "x"
    assert env_str({"A": " "}, "A") is None
    assert env_str({}, "A") is None


def test_models_have_no_default_in_code() -> None:
    with pytest.raises(LLMConfigError, match="LLM_FAST_MODEL"):
        load_settings({"LLM_STRONG_MODEL": "claude-sonnet-5-5"})
    with pytest.raises(LLMConfigError, match="LLM_STRONG_MODEL"):
        load_settings({"LLM_FAST_MODEL": "claude-haiku-5-5"})


def test_explicit_default_models_are_used_only_when_the_variables_are_missing() -> None:
    settings = load_settings({}, default_models=("fake-fast", "fake-strong"))
    assert (settings.fast_model, settings.strong_model) == ("fake-fast", "fake-strong")
    settings = load_settings({"LLM_FAST_MODEL": "claude-haiku-5-5"}, default_models=("fake-fast", "fake-strong"))
    assert (settings.fast_model, settings.strong_model) == ("claude-haiku-5-5", "fake-strong")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LLM_FAST_EFFORT", "extreme"),
        ("LLM_STRONG_EFFORT", "LOW"),
        ("LLM_STRONG_FALLBACKS", "on"),
        ("LLM_TIMEOUT_FAST_S", "0"),
        ("LLM_TIMEOUT_FAST_S", "-3"),
        ("LLM_TIMEOUT_STRONG_S", "soon"),
        ("LLM_TIMEOUT_STRONG_S", "nan"),
        ("LLM_TIMEOUT_STRONG_S", "inf"),
        ("LLM_MAX_RETRIES", "-1"),
        ("LLM_MAX_RETRIES", "1.5"),
        ("LLM_MAX_RETRIES", "two"),
        ("LLM_MAX_TOKENS_CLASSIFY", "0"),
        ("LLM_MAX_TOKENS_CHECK_BEAT", "-5"),
        ("LLM_MAX_TOKENS_ASSESS", "lots"),
    ],
)
def test_invalid_values_are_config_errors_that_name_the_variable(name: str, value: str) -> None:
    with pytest.raises(LLMConfigError, match=name):
        load_settings({**MODELS, name: value})


def test_helpers_pick_values_by_tier_and_task() -> None:
    settings = load_settings({**MODELS, "LLM_TIMEOUT_FAST_S": "3", "LLM_TIMEOUT_STRONG_S": "30"})
    assert settings.model_for(LlmTier.fast) == "claude-haiku-5-5"
    assert settings.model_for(LlmTier.strong) == "claude-sonnet-5-5"
    assert settings.timeout_for(LlmTier.fast) == 3.0
    assert settings.timeout_for(LlmTier.strong) == 30.0
    assert settings.max_tokens_for(LlmTask.classify) == 2048
    assert settings.max_tokens_for(LlmTask.check_beat) == 1024
    assert settings.max_tokens_for(LlmTask.assess) == 4096


def test_default_tier_by_task() -> None:
    assert DEFAULT_TIER_BY_TASK == {
        LlmTask.classify: LlmTier.fast,
        LlmTask.check_beat: LlmTier.fast,
        LlmTask.assess: LlmTier.strong,
        LlmTask.assistant: LlmTier.fast,
    }


def test_assistant_max_tokens_default_and_override() -> None:
    assert load_settings(MODELS).max_tokens_for(LlmTask.assistant) == 1024
    settings = load_settings({**MODELS, "LLM_MAX_TOKENS_ASSISTANT": "640"})
    assert settings.max_tokens_for(LlmTask.assistant) == 640
    assert settings.max_tokens_for(LlmTask.assess) == 4096
    with pytest.raises(LLMConfigError, match="LLM_MAX_TOKENS_ASSISTANT"):
        load_settings({**MODELS, "LLM_MAX_TOKENS_ASSISTANT": "0"})


def test_assistant_retries_a_transient_error_once_at_most() -> None:
    settings = load_settings({**MODELS, "LLM_MAX_RETRIES": "5"})
    assert settings.max_retries_for(LlmTask.assistant) == 1
    assert settings.max_retries_for(LlmTask.classify) == 5
    assert settings.max_retries_for(LlmTask.assess) == 5
    assert load_settings({**MODELS, "LLM_MAX_RETRIES": "0"}).max_retries_for(LlmTask.assistant) == 0
