"""The one place that asks for the time.

Code calls `clock.now()` (never `datetime.now()` directly) so a test can move the clock: it replaces `clock.now`.
That is how the tests check a session that expires after 7 days and a login lock that ends after 15 minutes.
"""

from __future__ import annotations

from datetime import UTC, datetime


def now() -> datetime:
    """The current time, timezone-aware, in UTC."""
    return datetime.now(UTC)


def epoch_s() -> int:
    """The current time as whole seconds since 1970 (cookie `exp`, DynamoDB `ttl`)."""
    return int(now().timestamp())


def iso_utc(moment: datetime) -> str:
    """`2026-11-29T08:02:00.000Z`: UTC, milliseconds, trailing Z (docs/contracts/api.md section 1)."""
    utc = moment.astimezone(UTC)
    return f"{utc:%Y-%m-%dT%H:%M:%S}.{utc.microsecond // 1000:03d}Z"
