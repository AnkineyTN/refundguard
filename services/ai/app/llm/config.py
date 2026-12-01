"""Settings of the LLM layer, read from environment variables (docs/contracts/llm.md sections 3 and 5).

Model names have no default here: they only come from ``LLM_FAST_MODEL`` and ``LLM_STRONG_MODEL``
(AGENTS.md rule 5). The one exception is the fake provider, whose callers pass ``default_models``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast, get_args

from app.llm.errors import LLMConfigError
from app.schemas.generated import LlmTask, LlmTier

Effort = Literal["low", "medium", "high", "xhigh", "max"]
FallbackMode = Literal["off", "default"]

EFFORTS: tuple[str, ...] = get_args(Effort)
FALLBACK_MODES: tuple[str, ...] = get_args(FallbackMode)

FAKE_FAST_MODEL = "fake-fast"
FAKE_STRONG_MODEL = "fake-strong"

DEFAULT_TIER_BY_TASK: Mapping[LlmTask, LlmTier] = {
    LlmTask.classify: LlmTier.fast,
    LlmTask.check_beat: LlmTier.fast,
    LlmTask.assess: LlmTier.strong,
    LlmTask.assistant: LlmTier.fast,
}

ASSISTANT_MAX_RETRIES = 1
"""The seller assistant retries a transient error once at most, so one call stays inside the 24 s of the API."""


@dataclass(frozen=True)
class LLMSettings:
    fast_model: str
    strong_model: str
    fast_effort: Effort = "low"
    strong_effort: Effort = "low"
    strong_fallbacks: FallbackMode = "off"
    timeout_fast_s: float = 10.0
    timeout_strong_s: float = 45.0
    max_retries: int = 2
    max_tokens_classify: int = 2048
    max_tokens_check_beat: int = 1024
    max_tokens_assess: int = 4096
    max_tokens_assistant: int = 1024

    def model_for(self, tier: LlmTier) -> str:
        return self.fast_model if tier is LlmTier.fast else self.strong_model

    def timeout_for(self, tier: LlmTier) -> float:
        return self.timeout_fast_s if tier is LlmTier.fast else self.timeout_strong_s

    def max_tokens_for(self, task: LlmTask) -> int:
        if task is LlmTask.classify:
            return self.max_tokens_classify
        if task is LlmTask.check_beat:
            return self.max_tokens_check_beat
        if task is LlmTask.assistant:
            return self.max_tokens_assistant
        return self.max_tokens_assess

    def max_retries_for(self, task: LlmTask) -> int:
        """Transient-error retries of ``task``: ``max_retries``, but at most one for the assistant."""
        if task is LlmTask.assistant:
            return min(self.max_retries, ASSISTANT_MAX_RETRIES)
        return self.max_retries


def env_str(env: Mapping[str, str], name: str) -> str | None:
    """The stripped value of ``name``, or None when it is unset or blank."""
    value = env.get(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def load_settings(env: Mapping[str, str], *, default_models: tuple[str, str] | None = None) -> LLMSettings:
    """Build the settings from ``env``. Raises ``LLMConfigError`` naming the variable that is wrong."""
    fast_model = env_str(env, "LLM_FAST_MODEL") or (default_models[0] if default_models else None)
    strong_model = env_str(env, "LLM_STRONG_MODEL") or (default_models[1] if default_models else None)
    missing = [
        name for name, value in (("LLM_FAST_MODEL", fast_model), ("LLM_STRONG_MODEL", strong_model)) if value is None
    ]
    if fast_model is None or strong_model is None:
        raise LLMConfigError(f"missing model configuration, no defaults exist: {', '.join(missing)}")
    return LLMSettings(
        fast_model=fast_model,
        strong_model=strong_model,
        fast_effort=cast(Effort, _choice(env, "LLM_FAST_EFFORT", EFFORTS, "low")),
        strong_effort=cast(Effort, _choice(env, "LLM_STRONG_EFFORT", EFFORTS, "low")),
        strong_fallbacks=cast(FallbackMode, _choice(env, "LLM_STRONG_FALLBACKS", FALLBACK_MODES, "off")),
        timeout_fast_s=_seconds(env, "LLM_TIMEOUT_FAST_S", 10.0),
        timeout_strong_s=_seconds(env, "LLM_TIMEOUT_STRONG_S", 45.0),
        max_retries=_integer(env, "LLM_MAX_RETRIES", 2, minimum=0),
        max_tokens_classify=_integer(env, "LLM_MAX_TOKENS_CLASSIFY", 2048, minimum=1),
        max_tokens_check_beat=_integer(env, "LLM_MAX_TOKENS_CHECK_BEAT", 1024, minimum=1),
        max_tokens_assess=_integer(env, "LLM_MAX_TOKENS_ASSESS", 4096, minimum=1),
        max_tokens_assistant=_integer(env, "LLM_MAX_TOKENS_ASSISTANT", 1024, minimum=1),
    )


def _choice(env: Mapping[str, str], name: str, allowed: tuple[str, ...], default: str) -> str:
    value = env_str(env, name)
    if value is None:
        return default
    if value not in allowed:
        raise LLMConfigError(f"{name} must be one of {', '.join(allowed)}, got {value!r}")
    return value


def _seconds(env: Mapping[str, str], name: str, default: float) -> float:
    value = env_str(env, name)
    if value is None:
        return default
    try:
        seconds = float(value)
    except ValueError:
        raise LLMConfigError(f"{name} must be a positive number of seconds, got {value!r}") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise LLMConfigError(f"{name} must be a positive number of seconds, got {value!r}")
    return seconds


def _integer(env: Mapping[str, str], name: str, default: int, *, minimum: int) -> int:
    value = env_str(env, name)
    if value is None:
        return default
    try:
        number = int(value)
    except ValueError:
        raise LLMConfigError(f"{name} must be an integer >= {minimum}, got {value!r}") from None
    if number < minimum:
        raise LLMConfigError(f"{name} must be an integer >= {minimum}, got {value!r}")
    return number
