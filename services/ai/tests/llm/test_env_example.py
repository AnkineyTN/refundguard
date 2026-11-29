"""services/ai/.env.example must list every variable of docs/contracts/llm.md section 5, with no secret in it."""

from __future__ import annotations

import re
from pathlib import Path

from app.llm.anthropic_client import AnthropicClient
from app.llm.config import load_settings
from app.llm.factory import build_llm_runner
from app.llm.pricing import PriceTable

EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"

# docs/contracts/llm.md section 5
CONTRACT_VARIABLES = {
    "LLM_PROVIDER",
    "LLM_FAST_MODEL",
    "LLM_STRONG_MODEL",
    "LLM_FAST_EFFORT",
    "LLM_STRONG_EFFORT",
    "LLM_STRONG_FALLBACKS",
    "LLM_TIMEOUT_FAST_S",
    "LLM_TIMEOUT_STRONG_S",
    "LLM_MAX_RETRIES",
    "LLM_MAX_TOKENS_CLASSIFY",
    "LLM_MAX_TOKENS_CHECK_BEAT",
    "LLM_MAX_TOKENS_ASSESS",
    "LLM_PRICES_JSON",
    "TK_ANTHROPIC_API_KEY",
    "ANTHROPIC_KEY_PARAM",
    "FAKE_LLM_FIXTURES",
}


def parse_example() -> dict[str, str]:
    variables: dict[str, str] = {}
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, separator, value = line.partition("=")
        assert separator, f"not a NAME=value line: {line!r}"
        variables[name.strip()] = value.strip()
    return variables


def test_every_contract_variable_is_listed_and_nothing_else() -> None:
    assert set(parse_example()) == CONTRACT_VARIABLES


def test_the_keys_are_left_blank() -> None:
    variables = parse_example()
    assert variables["TK_ANTHROPIC_API_KEY"] == ""
    assert variables["ANTHROPIC_KEY_PARAM"] == ""


def test_the_file_holds_no_secret_and_never_names_the_sdks_default_key_variable() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert not re.search(r"sk-ant|api03", text)
    assert not re.search(r"(?<![A-Z_])ANTHROPIC_API_KEY", text)


def test_the_listed_values_are_the_documented_defaults() -> None:
    variables = parse_example()
    documented = load_settings({"LLM_FAST_MODEL": "claude-haiku-5-5", "LLM_STRONG_MODEL": "claude-sonnet-5-5"})
    assert load_settings(variables) == documented


def test_a_copy_of_the_example_with_a_key_builds_the_anthropic_runner_offline() -> None:
    runner = build_llm_runner({**parse_example(), "TK_ANTHROPIC_API_KEY": "dummy-key-dummy-for-the-test"})
    assert isinstance(runner.client, AnthropicClient)
    assert runner.client.sdk.api_key == "dummy-key-dummy-for-the-test"
    assert PriceTable.from_env(parse_example()).cost_usd_micros("claude-haiku-5-5", 1500, 200) == 250
