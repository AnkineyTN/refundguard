"""Daily rate limits (docs/contracts/api.md section 2 "Giới hạn tần suất", data.md `counters`).

Six limits, each a counter item `<kind>#<scope>#<YYYY-MM-DD>` (UTC day) with `count` and `ttl` (2 days):

| kind        | scope        | where                                          | limit                         |
|-------------|--------------|------------------------------------------------|-------------------------------|
| `requests`  | IP hash      | endpoint 20, before `classify`                 | `RATE_REQUESTS_PER_IP_DAY`    |
| `sessions`  | shop id      | endpoint 20, when the request has a capture    | `RATE_SESSIONS_PER_SHOP_DAY`  |
| `images`    | shop id      | endpoint 6                                     | `RATE_IMAGES_PER_SHOP_DAY`    |
| `assistant` | shop id      | endpoint 32, before the first round            | `RATE_ASSISTANT_PER_SHOP_DAY` |
| `emails`    | shop id      | endpoint 15, after the decision is saved       | `RATE_EMAILS_PER_SHOP_DAY`    |
| `email_to`  | address hash | endpoint 15, after the `emails` place          | `RATE_EMAILS_PER_RECIPIENT_DAY` |

The two `emails` limits (E2) differ from the others: a place is never given back (not even when SMTP fails), and a used
up limit is not a `429` but a decision email that is `failed`; the decision itself is already saved.

A place is taken by one atomic conditional `ADD` (`attribute_not_exists(#c) OR #c < :max`), the same way
`lookup_guard.reserve` does it, so N calls at once never take more than N places. Past the limit the answer is
`429 rate_limited` with `retry_after_s` = the seconds left until 00:00 UTC.

A place is given back (`Holds.release_all`) when a later step fails for a reason of the system (`503
daily_cap_reached`, `502 ai_unavailable`, a lost conditional write, a bug), so a fault of ours never uses up a
person's limit. The counter holds an IP only as the keyed hash the caller passes in.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from botocore.exceptions import ClientError

from app import clock, db
from app.errors import rate_limited

logger = logging.getLogger(__name__)

COUNTER_TTL_S = 2 * 24 * 60 * 60
_DAY_S = 24 * 60 * 60

REQUESTS = "requests"
SESSIONS = "sessions"
IMAGES = "images"
ASSISTANT = "assistant"
EMAILS = "emails"  # E2: decision emails per shop (scope: shop id)
EMAIL_TO = "email_to"  # E2: decision emails per recipient (scope: keyed hash of the normalized address)


def _day(now_s: int) -> str:
    return datetime.fromtimestamp(now_s, UTC).strftime("%Y-%m-%d")


def counter_key(kind: str, scope: str, now_s: int) -> str:
    return f"{kind}#{scope}#{_day(now_s)}"


def retry_after_s(now_s: int) -> int:
    """Seconds from `now_s` to 00:00 UTC of the next day (at least 1)."""
    return max(1, _DAY_S - now_s % _DAY_S)


def _condition_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def used(kind: str, scope: str, now_s: int) -> int:
    """The places taken so far today (0 when none)."""
    item = db.get_item("counters", {"counter_key": counter_key(kind, scope, now_s)}, attributes=["count"])
    return int(item["count"]) if item and "count" in item else 0


def check(kind: str, scope: str, limit: int, now_s: int) -> None:
    """Raise `429 rate_limited` when today's limit is already used up. Takes no place: it is a cheap look, used to
    refuse before an expensive step; the atomic `reserve` is what enforces the limit."""
    if used(kind, scope, now_s) >= limit:
        raise rate_limited(retry_after_s(now_s))


def _reserve(kind: str, scope: str, limit: int, now_s: int) -> None:
    try:
        db.dynamodb_client().update_item(
            TableName=db.table_name("counters"),
            Key={"counter_key": counter_key(kind, scope, now_s)},
            UpdateExpression="ADD #c :one SET #ttl = :ttl",
            ConditionExpression="attribute_not_exists(#c) OR #c < :max",
            ExpressionAttributeNames={"#c": "count", "#ttl": "ttl"},
            ExpressionAttributeValues={":one": 1, ":ttl": now_s + COUNTER_TTL_S, ":max": limit},
        )
    except ClientError as error:
        if not _condition_failed(error):
            raise
        raise rate_limited(retry_after_s(now_s)) from None


def _release(kind: str, scope: str, now_s: int) -> None:
    try:
        db.dynamodb_client().update_item(
            TableName=db.table_name("counters"),
            Key={"counter_key": counter_key(kind, scope, now_s)},
            UpdateExpression="ADD #c :minus",
            ConditionExpression="#c > :zero",  # never below 0, and never creates the item
            ExpressionAttributeNames={"#c": "count"},
            ExpressionAttributeValues={":minus": -1, ":zero": 0},
        )
    except ClientError as error:
        if not _condition_failed(error):
            raise


@dataclass(slots=True)
class Holds:
    """The places one call has taken. `release_all` gives every one back, once, and never raises: it runs while
    another error is on its way, and a counter that could not be fixed is not worth hiding that error."""

    _taken: list[tuple[str, str, int]] = field(default_factory=list)

    def reserve(self, kind: str, scope: str, limit: int, now_s: int | None = None) -> None:
        """Take one place of `kind` for `scope`, or raise `429 rate_limited`. `now_s` fixes the day of the place."""
        moment = clock.epoch_s() if now_s is None else now_s
        _reserve(kind, scope, limit, moment)
        self._taken.append((kind, scope, moment))

    def release_all(self) -> None:
        taken, self._taken = self._taken, []
        for kind, scope, moment in taken:
            try:
                _release(kind, scope, moment)
            except Exception as error:  # noqa: BLE001  the original failure matters more
                logger.warning("rate_limit_release_failed kind=%s type=%s", kind, type(error).__name__)
