"""build_llm_runner: pick the provider, read the configuration and return a ready ``LLMRunner``.

The Anthropic key comes from the ``api_key`` argument or from ``TK_ANTHROPIC_API_KEY`` and from nowhere
else (AGENTS.md rule 10): the SDK's own default key variable is never consulted, because Claude Code
uses it for its own subscription.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from app.llm.base import LLMClient
from app.llm.config import FAKE_FAST_MODEL, FAKE_STRONG_MODEL, env_str, load_settings
from app.llm.errors import LLMConfigError
from app.llm.fake import FakeLLMClient
from app.llm.pricing import PriceTable
from app.llm.runner import LLMRunner
from app.schemas.generated import LlmProvider

API_KEY_VARIABLE = "TK_ANTHROPIC_API_KEY"


def build_llm_runner(
    env: Mapping[str, str] | None = None,
    *,
    api_key: str | None = None,
    provider: str | None = None,
) -> LLMRunner:
    """Build the runner described by ``env`` (default: the process environment).

    ``provider`` overrides ``LLM_PROVIDER``. ``api_key`` overrides ``TK_ANTHROPIC_API_KEY``: the Lambda
    entrypoint reads the key from SSM and passes it here. Raises ``LLMConfigError`` for anything missing
    or invalid, including a configured model that has no price, before any call is made.
    """
    source = os.environ if env is None else env
    name = (provider.strip() if provider else None) or env_str(source, "LLM_PROVIDER")
    if name is None:
        raise LLMConfigError("LLM_PROVIDER is required (anthropic or fake)")
    try:
        kind = LlmProvider(name)
    except ValueError:
        raise LLMConfigError(f"unknown LLM_PROVIDER {name!r} (anthropic or fake)") from None

    prices = PriceTable.from_env(source)
    client: LLMClient
    if kind is LlmProvider.fake:
        settings = load_settings(source, default_models=(FAKE_FAST_MODEL, FAKE_STRONG_MODEL))
        fixtures = env_str(source, "FAKE_LLM_FIXTURES")
        client = FakeLLMClient.from_fixture_dir(fixtures) if fixtures else FakeLLMClient()
    elif kind is LlmProvider.anthropic:
        key = (api_key.strip() if api_key else None) or env_str(source, API_KEY_VARIABLE)
        missing = [
            variable
            for variable, value in (
                ("LLM_FAST_MODEL", env_str(source, "LLM_FAST_MODEL")),
                ("LLM_STRONG_MODEL", env_str(source, "LLM_STRONG_MODEL")),
                (f"{API_KEY_VARIABLE} (or the api_key argument)", key),
            )
            if value is None
        ]
        if missing:
            raise LLMConfigError(f"missing configuration for the anthropic provider: {', '.join(missing)}")
        settings = load_settings(source)
        # imported here so the fake provider never loads the SDK
        from app.llm.anthropic_client import AnthropicClient

        client = AnthropicClient(
            key,
            fast_effort=settings.fast_effort,
            strong_effort=settings.strong_effort,
            strong_fallbacks=settings.strong_fallbacks,
        )
    else:
        raise LLMConfigError(f"the {kind.value} provider is not implemented (experiments only, P2)")
    return LLMRunner(client, settings, prices)
