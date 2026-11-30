"""app.clock: the one place that asks for the time, and the timestamp format of api.md section 1."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from app import clock
from tests.fake_clock import FakeClock


def test_now_is_timezone_aware_utc() -> None:
    moment = clock.now()
    assert moment.tzinfo is not None
    assert moment.utcoffset() == timedelta(0)


def test_epoch_s_is_a_whole_number_of_seconds() -> None:
    assert isinstance(clock.epoch_s(), int)


def test_epoch_s_follows_now(fake_clock: FakeClock) -> None:
    assert clock.epoch_s() == int(datetime(2026, 11, 29, 8, 0, 0, tzinfo=UTC).timestamp())
    fake_clock.advance(90)
    assert clock.epoch_s() == int(datetime(2026, 11, 29, 8, 1, 30, tzinfo=UTC).timestamp())


def test_iso_utc_has_milliseconds_and_a_z() -> None:
    assert clock.iso_utc(datetime(2026, 11, 29, 8, 2, 0, 50_000, tzinfo=UTC)) == "2026-11-29T08:02:00.050Z"
    assert clock.iso_utc(datetime(2026, 11, 29, 8, 2, 0, 0, tzinfo=UTC)) == "2026-11-29T08:02:00.000Z"
    assert clock.iso_utc(datetime(2026, 1, 2, 3, 4, 5, 999_999, tzinfo=UTC)) == "2026-01-02T03:04:05.999Z"


def test_iso_utc_converts_other_zones_to_utc() -> None:
    vietnam = timezone(timedelta(hours=7))
    assert clock.iso_utc(datetime(2026, 11, 29, 15, 2, 0, tzinfo=vietnam)) == "2026-11-29T08:02:00.000Z"
