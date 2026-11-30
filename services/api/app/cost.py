"""The daily cost counter and the caps on it (docs/contracts/data.md `counters`, api.md section 2 "Trần chi phí").

The counter is the item `cost#<YYYY-MM-DD>` (UTC day) with `cost_usd_micros`, `llm_calls` and `ttl` (35 days). It is
only ever added to, by an atomic `ADD`, and holds the real cost of the calls that were made; an estimate is never
written to it.

- `add_usage` is called for every model call the API sees, a failed one included (`error.llm_usage`).
- `today_micros` reads the counter, `hard_cap_reached` and `choose_tier` apply `DAILY_COST_HARD_USD` and
  `DAILY_COST_SOFT_USD` to it. C3b (the pipeline) and C4 use the same functions.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from app import clock, db
from app.config import Settings, get_settings
from app.schemas.generated import LlmTier, LlmUsage

COUNTER_TTL_S = 35 * 24 * 60 * 60
_MICROS_PER_USD = 1_000_000


def counter_key(moment: datetime | None = None) -> str:
    """`cost#2026-11-29` for the UTC day of `moment` (now by default)."""
    day = (moment or clock.now()).astimezone(UTC).strftime("%Y-%m-%d")
    return f"cost#{day}"


def usd_to_micros(usd: Decimal) -> int:
    return int(usd * _MICROS_PER_USD)


def add_usage(usage: Sequence[LlmUsage]) -> None:
    """Add the cost and the number of calls of `usage` to today's counter, in one atomic `ADD`.

    Nothing is written for an empty list. A call that failed still cost money, so every entry counts.
    """
    if not usage:
        return
    now = clock.now()
    db.dynamodb_client().update_item(
        TableName=db.table_name("counters"),
        Key={"counter_key": counter_key(now)},
        UpdateExpression="ADD cost_usd_micros :cost, llm_calls :calls SET #ttl = :ttl",
        ExpressionAttributeNames={"#ttl": "ttl"},
        ExpressionAttributeValues={
            ":cost": sum(entry.cost_usd_micros for entry in usage),
            ":calls": len(usage),
            ":ttl": int(now.timestamp()) + COUNTER_TTL_S,
        },
    )


def today_micros() -> int:
    """The cost counted so far today, in micro-USD (0 when nothing has been counted)."""
    item = db.get_item("counters", {"counter_key": counter_key()}, attributes=["cost_usd_micros"])
    return int(item["cost_usd_micros"]) if item and "cost_usd_micros" in item else 0


def hard_cap_micros(settings: Settings | None = None) -> int:
    return usd_to_micros((settings or get_settings()).daily_cost_hard_usd)


def soft_cap_micros(settings: Settings | None = None) -> int:
    return usd_to_micros((settings or get_settings()).daily_cost_soft_usd)


def hard_cap_reached(settings: Settings | None = None) -> bool:
    """Today's cost has reached `DAILY_COST_HARD_USD`: no new request is taken (`503 daily_cap_reached`)."""
    return today_micros() >= hard_cap_micros(settings)


def soft_cap_exceeded(settings: Settings | None = None) -> bool:
    """Today's cost is above `DAILY_COST_SOFT_USD`: the pipeline assesses with the `fast` tier."""
    return today_micros() > soft_cap_micros(settings)


def choose_tier(strong_estimate_micros: int, settings: Settings | None = None) -> LlmTier:
    """`strong` when today's cost plus the estimate (at the strong tier) stays within the soft cap, else `fast`."""
    fits = today_micros() + strong_estimate_micros <= soft_cap_micros(settings)
    return LlmTier.strong if fits else LlmTier.fast
