"""Price table and cost calculation (docs/contracts/llm.md section 6).

Prices are USD per million tokens, which is also micro-USD per token, so
``cost_usd_micros = ceil(input_tokens * input_price + output_tokens * output_price)``.
Prices are ``Decimal`` so the rounding never depends on binary floating point (0.1 * 30 is 3.0000000000000004).
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from app.llm.config import FAKE_FAST_MODEL, FAKE_STRONG_MODEL, env_str
from app.llm.errors import LLMConfigError

logger = logging.getLogger(__name__)

LONG_CONTEXT_THRESHOLD = 100_000
"""Haiku switches to its higher price for calls with more than this many input tokens."""

_OVERRIDE_KEYS = frozenset({"input", "output", "long_input", "long_output", "long_above_tokens"})

# The API may answer with the dated snapshot of the model that was asked for (claude-haiku-5-5-20261001).
_SNAPSHOT_SUFFIX = re.compile(r"-\d{8}$")


@dataclass(frozen=True)
class ModelPrice:
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    long_input_per_mtok: Decimal | None = None
    long_output_per_mtok: Decimal | None = None
    long_above_tokens: int = LONG_CONTEXT_THRESHOLD

    def cost_usd_micros(self, input_tokens: int, output_tokens: int) -> int:
        input_price, output_price = self.input_per_mtok, self.output_per_mtok
        if (
            self.long_input_per_mtok is not None
            and self.long_output_per_mtok is not None
            and input_tokens > self.long_above_tokens
        ):
            input_price, output_price = self.long_input_per_mtok, self.long_output_per_mtok
        return math.ceil(Decimal(input_tokens) * input_price + Decimal(output_tokens) * output_price)


def _price(input_per_mtok: str, output_per_mtok: str) -> ModelPrice:
    return ModelPrice(Decimal(input_per_mtok), Decimal(output_per_mtok))


DEFAULT_PRICES: Mapping[str, ModelPrice] = {
    "claude-haiku-5-5": ModelPrice(
        Decimal("0.10"),
        Decimal("0.50"),
        long_input_per_mtok=Decimal("0.50"),
        long_output_per_mtok=Decimal("2.50"),
    ),
    "claude-sonnet-5-5": _price("2", "10"),
    # Present so the cost is right when the API answers with a fallback model.
    "claude-sonnet-5": _price("2", "10"),
    "claude-opus-5-5": _price("4", "20"),
    FAKE_FAST_MODEL: _price("0", "0"),
    FAKE_STRONG_MODEL: _price("0", "0"),
}


class PriceTable:
    def __init__(self, prices: Mapping[str, ModelPrice]) -> None:
        self._prices = dict(prices)

    @classmethod
    def default(cls) -> PriceTable:
        return cls(DEFAULT_PRICES)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> PriceTable:
        """The default table, with the models named in ``LLM_PRICES_JSON`` replaced or added."""
        text = env_str(env, "LLM_PRICES_JSON")
        table = dict(DEFAULT_PRICES)
        if text is not None:
            table.update(parse_prices_json(text))
        return cls(table)

    def _find(self, model: str) -> ModelPrice | None:
        """The entry for ``model``; a dated snapshot such as ``claude-haiku-5-5-20261001`` counts as its base model."""
        found = self._prices.get(model)
        if found is None:
            base = _SNAPSHOT_SUFFIX.sub("", model)
            if base != model:
                found = self._prices.get(base)
        return found

    def __contains__(self, model: object) -> bool:
        return isinstance(model, str) and self._find(model) is not None

    def price(self, model: str) -> ModelPrice:
        """The price of a configured model; ``LLMConfigError`` when there is none."""
        found = self._find(model)
        if found is None:
            raise LLMConfigError(f"no price for model {model!r}: add it to LLM_PRICES_JSON")
        return found

    def cost_usd_micros(self, model: str, input_tokens: int, output_tokens: int) -> int:
        """Cost of one call. A model that is not in the table is billed at the most expensive known price."""
        known = self._find(model)
        if known is not None:
            return known.cost_usd_micros(input_tokens, output_tokens)
        logger.warning("model %r is not in the price table; billing it at the most expensive known price", model)
        return max(price.cost_usd_micros(input_tokens, output_tokens) for price in self._prices.values())


def parse_prices_json(text: str) -> dict[str, ModelPrice]:
    """Parse ``LLM_PRICES_JSON``: ``{"model": {"input": 0.1, "output": 0.5}}``.

    An entry replaces the whole price of that model. It may also carry a higher price for long calls:
    ``long_input`` and ``long_output`` together, applying above ``long_above_tokens`` input tokens
    (default 100000). Anything else in an entry is rejected so a typo cannot pass silently.
    """
    try:
        raw = json.loads(text, parse_float=Decimal, parse_int=Decimal)
    except json.JSONDecodeError as error:
        raise LLMConfigError(
            f"LLM_PRICES_JSON is not valid JSON: {error.msg} (line {error.lineno}, column {error.colno})"
        ) from None
    if not isinstance(raw, dict):
        raise LLMConfigError("LLM_PRICES_JSON must be a JSON object mapping model names to prices")
    return {model: _parse_entry(model, entry) for model, entry in raw.items()}


def _parse_entry(model: str, entry: object) -> ModelPrice:
    if not model.strip():
        raise LLMConfigError("LLM_PRICES_JSON has an empty model name")
    if not isinstance(entry, dict):
        raise LLMConfigError(f"LLM_PRICES_JSON: the price of {model!r} must be an object")
    unknown = sorted(set(entry) - _OVERRIDE_KEYS)
    if unknown:
        raise LLMConfigError(f"LLM_PRICES_JSON: unknown key(s) for {model!r}: {', '.join(unknown)}")
    if "input" not in entry or "output" not in entry:
        raise LLMConfigError(f"LLM_PRICES_JSON: {model!r} needs both 'input' and 'output'")
    if ("long_input" in entry) != ("long_output" in entry):
        raise LLMConfigError(f"LLM_PRICES_JSON: {model!r} needs 'long_input' and 'long_output' together")
    threshold = LONG_CONTEXT_THRESHOLD
    if "long_above_tokens" in entry:
        if "long_input" not in entry:
            raise LLMConfigError(f"LLM_PRICES_JSON: {model!r} has 'long_above_tokens' without long prices")
        value = _number(model, "long_above_tokens", entry["long_above_tokens"])
        if value <= 0 or value != value.to_integral_value():
            raise LLMConfigError(f"LLM_PRICES_JSON: 'long_above_tokens' of {model!r} must be a positive integer")
        threshold = int(value)
    return ModelPrice(
        _number(model, "input", entry["input"]),
        _number(model, "output", entry["output"]),
        _number(model, "long_input", entry["long_input"]) if "long_input" in entry else None,
        _number(model, "long_output", entry["long_output"]) if "long_output" in entry else None,
        threshold,
    )


def _number(model: str, key: str, value: object) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise LLMConfigError(f"LLM_PRICES_JSON: {key!r} of {model!r} must be a number >= 0")
    return value
