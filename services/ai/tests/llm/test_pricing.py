from __future__ import annotations

import json
import logging
from decimal import Decimal

import pytest

from app.llm.config import LLMSettings
from app.llm.errors import LLMConfigError
from app.llm.fake import FakeLLMClient
from app.llm.pricing import DEFAULT_PRICES, ModelPrice, PriceTable, parse_prices_json
from app.llm.runner import LLMRunner

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"


def test_default_table_has_the_contract_prices() -> None:
    table = PriceTable.default()
    assert table.price(HAIKU).input_per_mtok == Decimal("0.10")
    assert table.price(HAIKU).output_per_mtok == Decimal("0.50")
    assert (table.price(SONNET).input_per_mtok, table.price(SONNET).output_per_mtok) == (2, 10)
    assert (table.price("claude-sonnet-5").input_per_mtok, table.price("claude-sonnet-5").output_per_mtok) == (2, 10)
    assert (table.price("claude-opus-5-5").input_per_mtok, table.price("claude-opus-5-5").output_per_mtok) == (4, 20)
    assert table.price("fake-fast").input_per_mtok == 0
    assert table.price("fake-strong").output_per_mtok == 0
    assert set(DEFAULT_PRICES) >= {HAIKU, SONNET, "claude-sonnet-5", "claude-opus-5-5", "fake-fast", "fake-strong"}


@pytest.mark.parametrize(
    ("model", "input_tokens", "output_tokens", "micros"),
    [
        (HAIKU, 1500, 200, 250),  # plan.md: 1,500 in + 200 out
        (SONNET, 7180, 900, 23360),  # plan.md: 7,180 in + 900 out
        ("claude-sonnet-5", 1000, 100, 3000),
        ("claude-opus-5-5", 1000, 100, 6000),
        (HAIKU, 0, 0, 0),
        ("fake-fast", 123456, 789, 0),
    ],
)
def test_cost_is_input_times_input_price_plus_output_times_output_price(
    model: str, input_tokens: int, output_tokens: int, micros: int
) -> None:
    assert PriceTable.default().cost_usd_micros(model, input_tokens, output_tokens) == micros


def test_cost_is_rounded_up_to_a_whole_micro_dollar() -> None:
    table = PriceTable.default()
    assert table.cost_usd_micros(HAIKU, 1, 0) == 1  # 0.1 -> 1
    assert table.cost_usd_micros(HAIKU, 0, 1) == 1  # 0.5 -> 1
    assert table.cost_usd_micros(HAIKU, 11, 0) == 2  # 1.1 -> 2
    assert table.cost_usd_micros(HAIKU, 10, 0) == 1  # exactly 1.0 stays 1 (no float noise)
    assert table.cost_usd_micros(HAIKU, 30, 0) == 3  # 0.1 * 30 is 3.0000000000000004 in binary floating point


def test_haiku_switches_to_the_long_context_price_above_100k_input_tokens() -> None:
    table = PriceTable.default()
    # at the threshold the normal price still applies, one token above it the 0.50 / 2.50 price does
    assert table.cost_usd_micros(HAIKU, 100_000, 1000) == 10_000 + 500
    assert table.cost_usd_micros(HAIKU, 100_001, 1000) == 50_001 + 2_500  # ceil(100001 * 0.5) + 1000 * 2.5
    assert table.cost_usd_micros(HAIKU, 150_000, 0) == 75_000


def test_sonnet_has_a_single_price_at_any_size() -> None:
    table = PriceTable.default()
    assert table.cost_usd_micros(SONNET, 200_000, 0) == 400_000


def test_override_replaces_the_named_models_and_keeps_the_rest() -> None:
    table = PriceTable.from_env({"LLM_PRICES_JSON": '{"claude-haiku-5-5": {"input": 1, "output": 2.5}}'})
    assert table.cost_usd_micros(HAIKU, 1000, 1000) == 1000 + 2500
    assert table.cost_usd_micros(HAIKU, 200_000, 0) == 200_000  # the override drops the long-context tier
    assert table.cost_usd_micros(SONNET, 1000, 1000) == 12_000  # untouched


def test_override_can_add_a_model_and_set_a_long_context_tier() -> None:
    entry = {"input": 3, "output": 15, "long_input": 6, "long_output": 22.5, "long_above_tokens": 200000}
    table = PriceTable.from_env({"LLM_PRICES_JSON": json.dumps({"claude-new-1": entry})})
    assert table.cost_usd_micros("claude-new-1", 200_000, 100) == 600_000 + 1500
    assert table.cost_usd_micros("claude-new-1", 200_001, 100) == 1_200_006 + 2250


def test_override_example_from_the_contract_parses() -> None:
    table = PriceTable.from_env({"LLM_PRICES_JSON": '{"claude-haiku-5-5": {"input": 0.1, "output": 0.5}}'})
    assert table.cost_usd_micros(HAIKU, 1500, 200) == 250


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_override_is_ignored(blank: str) -> None:
    assert PriceTable.from_env({"LLM_PRICES_JSON": blank}).cost_usd_micros(HAIKU, 1500, 200) == 250


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '"x"',
        '{"m": 5}',
        '{"m": {}}',
        '{"m": {"input": 1}}',
        '{"m": {"output": 1}}',
        '{"m": {"input": "1", "output": 2}}',
        '{"m": {"input": true, "output": 2}}',
        '{"m": {"input": -1, "output": 2}}',
        '{"m": {"input": 1, "output": 2, "typo": 3}}',
        '{"m": {"input": 1, "output": 2, "long_input": 3}}',
        '{"m": {"input": 1, "output": 2, "long_input": 3, "long_output": 4, "long_above_tokens": 0}}',
        '{"m": {"input": 1, "output": 2, "long_input": 3, "long_output": 4, "long_above_tokens": 1.5}}',
        '{"": {"input": 1, "output": 2}}',
        '{"m": {"input": NaN, "output": 2}}',
    ],
)
def test_invalid_override_is_a_config_error(text: str) -> None:
    with pytest.raises(LLMConfigError):
        parse_prices_json(text)
    with pytest.raises(LLMConfigError):
        PriceTable.from_env({"LLM_PRICES_JSON": text})


def test_unknown_model_is_billed_at_the_most_expensive_price_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    table = PriceTable.default()
    with caplog.at_level(logging.WARNING, logger="app.llm"):
        micros = table.cost_usd_micros("claude-brand-new-9", 1000, 100)
    assert micros == table.cost_usd_micros("claude-opus-5-5", 1000, 100) == 6000
    assert any("claude-brand-new-9" in record.getMessage() for record in caplog.records)
    assert all(record.levelno == logging.WARNING for record in caplog.records)


def test_known_model_does_not_warn(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="app.llm"):
        PriceTable.default().cost_usd_micros(SONNET, 10, 10)
    assert caplog.records == []


def test_most_expensive_follows_the_active_table() -> None:
    table = PriceTable({"a": ModelPrice(Decimal(1), Decimal(1)), "b": ModelPrice(Decimal(5), Decimal(5))})
    assert table.cost_usd_micros("zzz", 10, 10) == 100


def test_price_of_a_missing_model_is_a_config_error() -> None:
    with pytest.raises(LLMConfigError, match="claude-nope"):
        PriceTable.default().price("claude-nope")


def test_runner_refuses_a_configured_model_without_a_price() -> None:
    settings = LLMSettings(fast_model=HAIKU, strong_model="claude-no-price")
    with pytest.raises(LLMConfigError, match="claude-no-price"):
        LLMRunner(FakeLLMClient(), settings)
    settings = LLMSettings(fast_model="claude-no-price", strong_model=SONNET)
    with pytest.raises(LLMConfigError, match="claude-no-price"):
        LLMRunner(FakeLLMClient(), settings)


def test_runner_accepts_a_model_priced_through_the_override() -> None:
    prices = PriceTable.from_env({"LLM_PRICES_JSON": '{"claude-no-price": {"input": 1, "output": 1}}'})
    runner = LLMRunner(FakeLLMClient(), LLMSettings(fast_model="claude-no-price", strong_model=SONNET), prices)
    assert runner.settings.fast_model == "claude-no-price"


def test_a_dated_snapshot_of_a_known_model_is_priced_as_that_model_without_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    table = PriceTable.default()
    with caplog.at_level(logging.WARNING, logger="app.llm"):
        assert table.cost_usd_micros("claude-haiku-5-5-20261001", 1500, 200) == 250
        assert table.cost_usd_micros("claude-sonnet-5-5-20261001", 7180, 900) == 23360
        assert table.cost_usd_micros("claude-haiku-5-5-20261001", 150_000, 0) == 75_000  # long-context tier too
    assert caplog.records == []
    assert "claude-haiku-5-5-20261001" in table
    assert table.price("claude-sonnet-5-5-20261001") is table.price(SONNET)


def test_an_exact_entry_beats_the_base_model_of_a_snapshot() -> None:
    table = PriceTable.from_env({"LLM_PRICES_JSON": '{"claude-haiku-5-5-20261001": {"input": 9, "output": 9}}'})
    assert table.cost_usd_micros("claude-haiku-5-5-20261001", 10, 10) == 180
    assert table.cost_usd_micros("claude-haiku-5-5", 10, 10) == 6


def test_only_an_eight_digit_date_counts_as_a_snapshot_suffix(caplog: pytest.LogCaptureFixture) -> None:
    table = PriceTable.default()
    with caplog.at_level(logging.WARNING, logger="app.llm"):
        for name in ("claude-haiku-5-5-latest", "claude-haiku-5-5-2026", "claude-brand-new-9-20261001", "-20261001"):
            assert table.cost_usd_micros(name, 1000, 100) == 6000  # the most expensive entry
    assert len(caplog.records) == 4


def test_a_configured_snapshot_of_a_known_model_does_not_need_its_own_price() -> None:
    settings = LLMSettings(fast_model="claude-haiku-5-5-20261001", strong_model=SONNET)
    assert LLMRunner(FakeLLMClient(), settings).settings.fast_model == "claude-haiku-5-5-20261001"
