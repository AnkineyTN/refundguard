"""The buyer's side of the extra beat (A7a3): the session while `extra_pending`, the extra beats and how they end."""

from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Any

import pytest

from app.ai_client import CHECK_BEAT, FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import BeatCheckOutcome
from tests.capture.helpers import Started, complete, put_frames, upload_urls
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.extra_beat.helpers import (
    actions,
    buyer_call,
    deadline_of,
    detail,
    get_session,
    next_beat,
    play,
    request_row,
    session_row,
    to_awaiting,
)
from tests.fake_clock import FakeClock
from tests.pipeline.helpers import pipeline_event

pytestmark = pytest.mark.usefixtures("_moto")


def _post(started: Started, path: str, body: Any = None) -> dict[str, Any]:
    return buyer_call("POST", path, body=body, cookie=started.cookie)


def test_extra_beat_session_view_while_waiting_for_the_extra_beat(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, quantities=[3])
    started = aw.started
    response = get_session(started)
    assert response["statusCode"] == 200, response["body"]
    body = json_body(response)
    assert_matches_schema("buyer_session", body)
    assert body["status"] == "extra_pending"
    assert datetime.fromisoformat(body["extra_expires_at"]) == deadline_of(started)
    assert body["extra_items"] == [{"item_label": "Coc su", "quantity": 3}]
    assert datetime.fromisoformat(body["server_now"]) == fake_clock.now()
    assert [(beat["index"], beat["status"]) for beat in body["beats"]][-1] == (4, "pending")
    assert body["current_beat"] is None
    # The buyer never sees the target signal, a label or a score (api.md section 6, rule 7).
    for secret in ("damage_consistency", "target_signal", "need_more_evidence", "trust_score", '"label"'):
        assert secret not in response["body"]


def test_extra_beat_the_beat_is_shown_like_any_other(monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, quantities=[3])
    started = aw.started
    shown = next_beat(started)
    assert shown["statusCode"] == 200, shown["body"]
    view = json_body(shown)
    assert_matches_schema("beat_view", view)
    assert (view["index"], view["role"], view["attempt"], view["max_attempts"]) == (4, "extra", 1, 2)
    assert view["item_labels"] == ["Coc su"] and view["item_quantities"] == [3]
    assert view["time_limit_s"] == 20 and view["template_id"] == "extra_damage_angle"
    assert "target_signal" not in shown["body"]
    # Asking again while it runs gives the same beat.
    assert json_body(next_beat(started))["issued_at"] == view["issued_at"]
    # The session now shows the running beat.
    assert json_body(get_session(started))["current_beat"]["index"] == 4
    urls = upload_urls(started, 4)
    assert urls["statusCode"] == 200 and len(json_body(urls)["frames"]) == 3


def test_extra_beat_last_beat_done_completes_the_session_and_hands_the_line_back(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    response = play(started)
    assert response["statusCode"] == 200, response["body"]
    result = json_body(response)
    assert_matches_schema("beat_complete_result", result)
    assert (result["index"], result["outcome"], result["next"]) == (4, "pass", "done")

    assert session_row(started)["status"] == "complete"
    row = request_row(started)
    assert row["status"] == "assessing"
    assert row["items"][0]["extra"]["status"] == "done"
    assert trigger.invocations[-1] == {**pipeline_event(started), "reassess_item_ids": ["i1"]}
    summary = row["capture"][-1]
    assert summary["role"] == "extra" and summary["status"] == "passed"
    assert summary["attempts"][0]["outcome"] == "pass" and len(summary["attempts"][0]["frames"]) == 3
    assert "capture_completed" in actions(started)

    # After that the buyer's calls say the session is over.
    assert json_body(get_session(started))["status"] == "complete"
    for answer in (next_beat(started), complete(started, 4, 1)):
        assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"
    assert detail(started)["status"] == "assessing"


def test_extra_beat_two_lines_the_session_waits_for_both(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    first = json_body(play(started))
    assert (first["index"], first["next"]) == (5, "next_beat")
    row = request_row(started)
    assert [item["extra"]["status"] for item in row["items"]] == ["done", "pending"]
    assert session_row(started)["status"] == "extra_pending" and row["status"] == "awaiting_extra"
    session = json_body(get_session(started))
    assert session["extra_items"] == [{"item_label": "Dia su", "quantity": 1}]  # only what is still to be done
    second = json_body(play(started))
    assert (second["index"], second["next"]) == (6, "done")
    assert trigger.invocations[-1]["reassess_item_ids"] == ["i1", "i2"]
    assert [item["extra"]["status"] for item in request_row(started)["items"]] == ["done", "done"]


def test_extra_beat_retake_then_pass(monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_ai.beat_outcomes = deque([BeatCheckOutcome.fail])
    first = json_body(play(started))
    assert (first["outcome"], first["next"], first["attempts_left"]) == ("fail", "retry", 1)
    assert request_row(started)["items"][0]["extra"]["status"] == "pending"  # the beat is not closed yet
    second = json_body(play(started))
    assert (second["attempt"], second["outcome"], second["next"]) == (2, "pass", "done")
    summary = request_row(started)["capture"][-1]
    assert [attempt["outcome"] for attempt in summary["attempts"]] == ["fail", "pass"]


def test_extra_beat_a_late_try_counts_and_the_retake_is_shown(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert next_beat(started)["statusCode"] == 200
    fake_clock.advance(26)  # 20 s and the 5 s of grace are over, and 10 minutes are not
    shown = next_beat(started)
    assert shown["statusCode"] == 200, shown["body"]
    assert json_body(shown)["attempt"] == 2
    attempts = request_row(started)["capture"][-1]["attempts"]
    assert [(a["attempt"], a["outcome"]) for a in attempts] == [(1, "late"), (2, None)]


def test_extra_beat_a_late_last_try_ends_the_phase(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    for _ in range(2):
        assert next_beat(started)["statusCode"] == 200
        fake_clock.advance(26)
    answer = next_beat(started)  # the second try ran out too: the beat is `failed`, and it was the last one
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"
    assert session_row(started)["status"] == "complete"
    assert request_row(started)["items"][0]["extra"]["status"] == "done"
    assert trigger.invocations[-1]["reassess_item_ids"] == ["i1"]


def test_extra_beat_a_try_is_shown_only_if_it_can_finish_before_the_deadline(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance((deadline_of(started) - fake_clock.now()).total_seconds() - 24)  # under 20 + 5 s left
    answer = next_beat(started)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"
    row = request_row(started)
    assert row["status"] == "ready" and row["items"][0]["extra"]["status"] == "expired"
    assert "extra_beat_expired" in actions(started)
    assert session_row(started)["status"] == "complete"
    assert len(trigger.invocations) == 1  # nothing was photographed: nothing to assess again


def test_extra_beat_a_try_is_shown_with_exactly_enough_time(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance((deadline_of(started) - fake_clock.now()).total_seconds() - 25)
    shown = next_beat(started)
    assert shown["statusCode"] == 200, shown["body"]
    deadline = datetime.fromisoformat(json_body(shown)["deadline_at"])
    assert (deadline_of(started) - deadline).total_seconds() == 5  # its grace ends exactly at the end of the 10 minutes


def test_extra_beat_the_retake_is_not_shown_when_there_is_no_time_left(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance((deadline_of(started) - fake_clock.now()).total_seconds() - 40)
    fake_ai.beat_outcomes = deque([BeatCheckOutcome.fail])
    assert json_body(play(started))["next"] == "retry"
    fake_clock.advance(17)  # 23 s left: the retake needs 25
    answer = next_beat(started)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"
    row = request_row(started)
    assert row["status"] == "ready" and row["items"][0]["extra"]["status"] == "expired"  # the beat never closed


def test_extra_beat_handoff_works_while_waiting_and_the_old_device_is_refused(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    created = _post(started, "/api/buyer/session/handoff")
    assert created["statusCode"] == 201, created["body"]
    token = json_body(created)["handoff_url"].split("#", 1)[1]
    redeemed = buyer_call("POST", "/api/buyer/handoff/redeem", body={"token": token})
    assert redeemed["statusCode"] == 200, redeemed["body"]
    body = json_body(redeemed)
    assert body["status"] == "extra_pending" and body["extra_items"] == [{"item_label": "Coc su", "quantity": 1}]
    old = next_beat(started)  # the first device's cookie carries the old `dev`
    assert old["statusCode"] == 409 and error_code(old) == "session_moved"


def test_extra_beat_the_frames_of_the_extra_beat_are_checked_like_any_other(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert next_beat(started)["statusCode"] == 200
    put_frames(started, 4, 1, frames=(0, 1))  # one frame is missing
    missing = complete(started, 4, 1)
    assert missing["statusCode"] == 422 and error_code(missing) == "frames_missing"
    assert fake_ai.calls[CHECK_BEAT] == 3  # only the three of the first round: nothing was asked for this one
    assert request_row(started)["status"] == "awaiting_extra"
