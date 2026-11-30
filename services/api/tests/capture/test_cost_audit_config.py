"""`cost.py` (the daily counter and its caps), `audit.py` and the new settings of C2c."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from app import audit, cost, db
from app.config import ConfigError, Settings, get_settings
from app.schemas.generated import LlmTier, LlmUsage
from tests.fake_clock import FakeClock

pytestmark = pytest.mark.usefixtures("_moto")


def usage(micros: int, *, ok: bool = True) -> LlmUsage:
    return LlmUsage.model_validate(
        {
            "task": "check_beat",
            "tier": "fast",
            "provider": "anthropic",
            "model": "claude-haiku-5-5",
            "attempt": 1,
            "input_tokens": 10,
            "output_tokens": 5,
            "latency_ms": 100,
            "cost_usd_micros": micros,
            "ok": ok,
            "error_code": None if ok else "llm_timeout",
        }
    )


# ------------------------------------------------------------------------------------------ cost


def test_nothing_counted_reads_as_zero() -> None:
    assert cost.today_micros() == 0
    assert not cost.hard_cap_reached() and not cost.soft_cap_exceeded()


def test_add_usage_adds_cost_and_calls_atomically_across_calls() -> None:
    cost.add_usage([usage(300), usage(200, ok=False)])
    cost.add_usage([usage(5)])
    item = db.get_item("counters", {"counter_key": "cost#2026-11-29"})
    assert item is not None
    assert item["cost_usd_micros"] == 505 and item["llm_calls"] == 3
    assert item["ttl"] == int(datetime(2026, 11, 29, 8, tzinfo=UTC).timestamp()) + 35 * 24 * 3600
    assert cost.today_micros() == 505


def test_an_empty_usage_writes_nothing() -> None:
    cost.add_usage([])
    assert db.table("counters").scan()["Items"] == []


def test_each_utc_day_has_its_own_counter(fake_clock: FakeClock) -> None:
    cost.add_usage([usage(10)])
    fake_clock.advance(16 * 3600)  # 2026-11-30 00:00 UTC
    assert cost.counter_key() == "cost#2026-11-30"
    assert cost.today_micros() == 0
    cost.add_usage([usage(7)])
    assert cost.today_micros() == 7
    fake_clock.advance(-1)  # 23:59:59 of the day before
    assert cost.today_micros() == 10


def test_the_caps_come_from_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    assert cost.soft_cap_micros() == 900_000 and cost.hard_cap_micros() == 1_200_000
    monkeypatch.setenv("DAILY_COST_SOFT_USD", "0.5")
    monkeypatch.setenv("DAILY_COST_HARD_USD", "0.75")
    assert cost.soft_cap_micros() == 500_000 and cost.hard_cap_micros() == 750_000


def test_hard_cap_is_reached_at_the_cap_and_soft_cap_is_exceeded_above_it() -> None:
    cost.add_usage([usage(899_999)])
    assert not cost.soft_cap_exceeded()
    cost.add_usage([usage(1)])
    assert not cost.soft_cap_exceeded()  # exactly at the soft cap is not above it
    cost.add_usage([usage(1)])
    assert cost.soft_cap_exceeded() and not cost.hard_cap_reached()
    cost.add_usage([usage(299_999)])
    assert cost.hard_cap_reached()


def test_choose_tier_keeps_strong_while_the_estimate_fits_under_the_soft_cap() -> None:
    cost.add_usage([usage(100_000)])
    assert cost.choose_tier(800_000) is LlmTier.strong  # 100000 + 800000 = the cap
    assert cost.choose_tier(800_001) is LlmTier.fast


def test_usd_to_micros_is_exact_for_decimals() -> None:
    assert cost.usd_to_micros(Decimal("0.9")) == 900_000
    assert cost.usd_to_micros(Decimal("1.234567")) == 1_234_567


# ----------------------------------------------------------------------------------------- audit


def rows(request_id: str) -> list[dict[str, Any]]:
    found = db.table("audit_log").query(
        KeyConditionExpression="request_id = :r", ExpressionAttributeValues={":r": request_id}
    )["Items"]
    return sorted(found, key=lambda row: str(row["at_event"]))


def test_a_record_has_the_fields_of_data_md() -> None:
    audit.record("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "buyer", "request_created", "Người mua gửi yêu cầu.")
    (row,) = rows("01KB2Y3J6Q8W4N5T7V9XAC0DEF")
    assert row["shop_id"] == "k7m4q2xa" and row["actor"] == "buyer" and row["action"] == "request_created"
    assert row["detail_vi"] == "Người mua gửi yêu cầu."
    assert str(row["at"]).endswith("Z") and str(row["at_event"]).startswith(f"{row['at']}#")
    assert len(str(row["at_event"]).split("#")[1]) == 26


def test_lines_written_in_the_same_millisecond_keep_their_order() -> None:
    for number in range(20):
        audit.record("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "system", "beat_completed", f"Dòng {number}")
    assert [row["detail_vi"] for row in rows("01KB2Y3J6Q8W4N5T7V9XAC0DEF")] == [f"Dòng {n}" for n in range(20)]


def test_a_bad_actor_or_action_is_refused() -> None:
    with pytest.raises(ValueError, match="nobody"):
        audit.record("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "nobody", "request_created", None)
    with pytest.raises(ValueError, match="something_else"):
        audit.record("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "buyer", "something_else", None)


def test_best_effort_swallows_a_failed_write_and_logs_only_the_type(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Trần Văn Minh")

    monkeypatch.setattr(audit, "record", broken)
    audit.record_best_effort("k7m4q2xa", "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "buyer", "request_created", "x")
    assert "audit_write_failed" in caplog.text and "RuntimeError" in caplog.text
    assert "Trần" not in caplog.text


# ---------------------------------------------------------------------------------------- settings


def test_the_new_variables_have_the_defaults_of_infra_md() -> None:
    settings = Settings.from_env({})
    assert settings.cost_est_check_beat_micros == 500
    assert settings.cost_est_assess_strong_micros == 25_000
    assert settings.cost_est_assess_fast_micros == 1_500
    assert settings.ai_invoke_timeout_s == 25


def test_the_new_variables_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COST_EST_CHECK_BEAT_MICROS", "600")
    monkeypatch.setenv("COST_EST_ASSESS_STRONG_MICROS", "30000")
    monkeypatch.setenv("COST_EST_ASSESS_FAST_MICROS", "0")
    monkeypatch.setenv("AI_INVOKE_TIMEOUT_S", "20")
    settings = get_settings()
    assert (settings.cost_est_check_beat_micros, settings.cost_est_assess_strong_micros) == (600, 30_000)
    assert (settings.cost_est_assess_fast_micros, settings.ai_invoke_timeout_s) == (0, 20)


@pytest.mark.parametrize("name", ["COST_EST_CHECK_BEAT_MICROS", "COST_EST_ASSESS_STRONG_MICROS", "AI_INVOKE_TIMEOUT_S"])
@pytest.mark.parametrize("value", ["abc", "-1", "1.5", "１２"])
def test_a_bad_number_is_a_config_error_that_names_the_variable_only(name: str, value: str) -> None:
    with pytest.raises(ConfigError) as raised:
        Settings.from_env({name: value})
    assert name in str(raised.value) and value not in str(raised.value)


def test_a_timeout_of_zero_is_refused() -> None:
    with pytest.raises(ConfigError):
        Settings.from_env({"AI_INVOKE_TIMEOUT_S": "0"})
