"""Two writers end the extra beat phase at the same moment (A7a3): exactly one wins, the other reads again and answers
from the new state, and nobody gets a 500.

`SerialTransactions` is the device of the C2d and Q01 tests: both threads have read the rows before either writes
(the barrier), and moto runs the two transactions one after the other (the lock).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import db
from app.ai_client import FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from tests.capture.helpers import complete, put_frames
from tests.events import error_code, json_body
from tests.extra_beat.helpers import (
    SerialTransactions,
    actions,
    decide,
    detail,
    get_session,
    next_beat,
    request_row,
    seller_list,
    session_row,
    to_awaiting,
)
from tests.fake_clock import FakeClock

pytestmark = pytest.mark.usefixtures("_moto")


def _together(monkeypatch: pytest.MonkeyPatch, *calls: Callable[[], dict[str, Any]]) -> list[dict[str, Any]]:
    """Run `calls` at the same time with every `transact_write_items` waiting for the others."""
    serial = SerialTransactions(db.dynamodb_client(), parties=len(calls))
    monkeypatch.setattr(db, "dynamodb_client", lambda: serial)
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(call) for call in calls]
        return [future.result(timeout=60) for future in futures]


def test_extra_beat_race_seller_decision_and_the_last_beat_of_the_buyer(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert next_beat(started)["statusCode"] == 200
    put_frames(started, 4, 1)

    buyer, seller = _together(monkeypatch, lambda: complete(started, 4, 1), lambda: decide(started))

    row, session = request_row(started), session_row(started)
    assert session["status"] == "complete"
    assert {buyer["statusCode"], seller["statusCode"]} == {200, 409}  # exactly one side wrote
    if seller["statusCode"] == 200:  # the seller won
        assert buyer["statusCode"] == 409 and error_code(buyer) == "session_complete"
        assert row["status"] == "ready" and row["items"][0]["extra"]["status"] == "cancelled"
        assert row["items"][0]["decision"]["decision"] == "refund"
        assert len(trigger.invocations) == 1
        assert "extra_beat_cancelled" in actions(started)
    else:  # the buyer won: the line goes to the second look, and the seller is told to ask again
        assert error_code(seller) == "invalid_state"
        assert json_body(buyer)["next"] == "done"
        assert row["status"] == "assessing" and row["items"][0]["extra"]["status"] == "done"
        assert row["items"][0]["decision"] is None
        assert trigger.invocations[-1]["reassess_item_ids"] == ["i1"]
        assert "extra_beat_cancelled" not in actions(started)


def test_extra_beat_race_two_readers_after_the_deadline(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance(601)

    seller, buyer = _together(monkeypatch, lambda: _as_response(detail, started), lambda: get_session(started))

    assert seller["statusCode"] == 200 and json_body(seller)["status"] == "ready"
    assert buyer["statusCode"] == 200 and json_body(buyer)["status"] == "complete"
    assert request_row(started)["items"][0]["extra"]["status"] == "expired"
    assert session_row(started)["status"] == "complete"
    assert actions(started).count("extra_beat_expired") == 1  # only the writer that won logs it
    assert len(trigger.invocations) == 1


def test_extra_beat_race_a_decision_and_a_reader_at_the_deadline(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance(601)

    seller, buyer = _together(monkeypatch, lambda: decide(started), lambda: seller_list_as_response(started))

    assert seller["statusCode"] == 200, seller["body"]  # the clock ended the phase; the decision is a plain one
    assert buyer["statusCode"] == 200
    row = request_row(started)
    assert row["status"] == "ready" and row["items"][0]["extra"]["status"] == "expired"
    assert row["items"][0]["decision"]["decision"] == "refund"
    assert session_row(started)["status"] == "complete"
    assert actions(started).count("extra_beat_expired") == 1


def test_extra_beat_race_the_same_last_beat_sent_twice(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert next_beat(started)["statusCode"] == 200
    put_frames(started, 4, 1)

    first, second = _together(monkeypatch, lambda: complete(started, 4, 1), lambda: complete(started, 4, 1))

    assert sorted((first["statusCode"], second["statusCode"])) == [200, 409]
    loser = first if first["statusCode"] == 409 else second
    assert error_code(loser) == "session_complete"
    assert session_row(started)["status"] == "complete"
    assert request_row(started)["status"] == "assessing"
    assert [call for call in trigger.invocations if "reassess_item_ids" in call] == [
        {"shop_id": started.shop.shop_id, "request_id": started.request_id, "reassess_item_ids": ["i1"]}
    ]  # one reassessment, not two


def _as_response(read: Callable[[Any], dict[str, Any]], started: Any) -> dict[str, Any]:
    """Wrap a read that returns a body into the `{statusCode, body}` shape of the other calls."""
    return {"statusCode": 200, "body": json.dumps(read(started))}


def seller_list_as_response(started: Any) -> dict[str, Any]:
    return _as_response(seller_list, started)
