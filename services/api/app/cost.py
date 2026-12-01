"""The daily cost counter and the caps on it (docs/contracts/data.md `counters`, api.md section 2 "Trần chi phí").

The counter is the item `cost#<YYYY-MM-DD>` (UTC day) with `cost_usd_micros`, `llm_calls` and `ttl` (35 days). It is
only ever added to, by an atomic `ADD`, and holds the real cost of the calls that were made; an estimate is never
written to it.

- `add_usage` is called for every model call the API sees, a failed one included (`error.llm_usage`). Given the
  `shop_id` and `request_id` of the request the calls belong to, it also adds the same cost and number of calls to the
  `requests` row (`llm_cost_micros`, `llm_calls`, A6b2). That second write never fails the caller.
- `today_micros` reads the counter, `hard_cap_reached` and `choose_tier` apply `DAILY_COST_HARD_USD` and
  `DAILY_COST_SOFT_USD` to it. C3b (the pipeline) and C4 use the same functions.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from app import clock, db
from app.config import Settings, get_settings
from app.schemas.generated import LlmTier, LlmUsage

logger = logging.getLogger(__name__)

COUNTER_TTL_S = 35 * 24 * 60 * 60
_MICROS_PER_USD = 1_000_000


def counter_key(moment: datetime | None = None) -> str:
    """`cost#2026-11-29` for the UTC day of `moment` (now by default)."""
    day = (moment or clock.now()).astimezone(UTC).strftime("%Y-%m-%d")
    return f"cost#{day}"


def usd_to_micros(usd: Decimal) -> int:
    return int(usd * _MICROS_PER_USD)


def usage_micros(usage: Sequence[LlmUsage]) -> int:
    """The cost of `usage` in micro-USD, failed calls included."""
    return sum(entry.cost_usd_micros for entry in usage)


def add_usage(usage: Sequence[LlmUsage], *, shop_id: str | None = None, request_id: str | None = None) -> None:
    """Add the cost and the number of calls of `usage` to today's counter, in one atomic `ADD`.

    Nothing is written for an empty list. A call that failed still cost money, so every entry counts. With `shop_id`
    and `request_id` the same numbers are also added to that request (`add_request_usage`), whether or not the
    counter write worked.
    """
    if not usage:
        return
    try:
        _add_to_counter(usage)
    finally:
        if shop_id is not None and request_id is not None:
            add_request_usage(shop_id, request_id, usage)


def _add_to_counter(usage: Sequence[LlmUsage]) -> None:
    now = clock.now()
    db.dynamodb_client().update_item(
        TableName=db.table_name("counters"),
        Key={"counter_key": counter_key(now)},
        UpdateExpression="ADD cost_usd_micros :cost, llm_calls :calls SET #ttl = :ttl",
        ExpressionAttributeNames={"#ttl": "ttl"},
        ExpressionAttributeValues={
            ":cost": usage_micros(usage),
            ":calls": len(usage),
            ":ttl": int(now.timestamp()) + COUNTER_TTL_S,
        },
    )


def add_request_usage(shop_id: str, request_id: str, usage: Sequence[LlmUsage]) -> None:
    """Add the cost and the calls of `usage` to `llm_cost_micros` and `llm_calls` of the `requests` row.

    Only an existing row is touched (a missing one would otherwise be created half empty). This is bookkeeping for
    the evaluation export, so a failure is logged as `cost_per_request_failed` and never raised.
    """
    if not usage:
        return
    try:
        db.table("requests").update_item(
            Key={"shop_id": shop_id, "request_id": request_id},
            UpdateExpression="ADD llm_cost_micros :cost, llm_calls :calls",
            ConditionExpression="attribute_exists(request_id)",
            ExpressionAttributeValues={":cost": usage_micros(usage), ":calls": len(usage)},
        )
    except Exception as error:  # noqa: BLE001  the request goes on whatever happens here
        logger.error("cost_per_request_failed request_id=%s type=%s", request_id, type(error).__name__)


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
