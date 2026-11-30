"""A clock a test moves by hand. `fake_clock` in conftest.py installs it as `app.clock.now`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

START = datetime(2026, 11, 29, 8, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, start: datetime = START) -> None:
        self.current = start

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)

    @property
    def epoch_s(self) -> int:
        return int(self.current.timestamp())
