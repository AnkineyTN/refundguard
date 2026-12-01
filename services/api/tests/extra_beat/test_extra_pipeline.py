"""The pipeline and the extra beat (A7a3): who is invited after the first round, and the second assessment.

Everything runs on moto with `AI_RUNTIME=fake`. `EXTRA_BEAT_ENABLED=true` comes from the package's conftest.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from typing import Any

import pytest

from app import clock, db
from app.ai_client import ASSESS, EXTRA_BEAT, AiUnavailable, FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import BeatCheckOutcome, ExtraBeatReason, VerdictLabel
from tests.capture.helpers import Started, play
from tests.contract_schema import assert_matches_schema
from tests.events import json_body
from tests.extra_beat.helpers import (
    TRUSTED,
    actions,
    advance_to,
    buyer_call,
    detail,
    first_round,
    get_session,
    request_row,
    run_pipeline,
    session_row,
    to_awaiting,
)
from tests.fake_clock import FakeClock
from tests.pipeline.helpers import closeup_key, pipeline_event, set_status

pytestmark = pytest.mark.usefixtures("_moto")


def _expires(started: Started) -> datetime:
    return datetime.fromisoformat(str(session_row(started)["expires_at"]))


# ------------------------------------------------------------------------------------------- the invitation


def test_extra_beat_invitation_after_the_first_round(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    row, session = request_row(started), session_row(started)

    assert row["status"] == "awaiting_extra"
    assert (row["label"], row["trust_score"]) == ("need_more_evidence", 55)  # the first round's label and score
    assert row["assessed_at"] is not None
    assert row["items"][0]["verdict"]["label"] == "need_more_evidence"
    assert row["items"][0]["extra"] == {"status": "pending", "target_signal": "damage_consistency", "beat_index": 4}
    deadline = clock.iso_utc(fake_clock.now() + timedelta(seconds=600))
    assert row["extra_deadline_at"] == deadline and session["extra_deadline_at"] == deadline

    assert session["status"] == "extra_pending"
    assert [(beat["index"], beat["status"]) for beat in session["beats"]] == [
        (1, "passed"),
        (2, "passed"),
        (3, "passed"),
        (4, "pending"),
    ]
    assert [entry["item_id"] for entry in session["extra"]] == ["i1"]
    assert session["extra"][0]["beat"]["role"] == "extra" and session["extra"][0]["beat"]["index"] == 4
    assert session["current_index"] == 4

    assert [beat["role"] for beat in row["capture"]] == ["overview", "closeup", "rotate", "extra"]
    assert row["capture"][3]["status"] == "pending" and row["capture"][3]["attempts"] == []
    assert "extra_beat_requested" in actions(started)
    assert fake_ai.calls[EXTRA_BEAT] == 1 and fake_ai.calls[ASSESS] == 1
    assert fake_ai.requests[EXTRA_BEAT][0].input.index == 4


def test_extra_beat_deadline_is_capped_by_the_end_of_the_session(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(
        monkeypatch,
        fake_ai,
        before_pipeline=lambda started: advance_to(fake_clock, _expires(started), seconds_before=120),
    )
    session = session_row(aw.started)
    assert session["extra_deadline_at"] == session["expires_at"]  # 120 s are left, not 600
    assert request_row(aw.started)["extra_deadline_at"] == session["expires_at"]


def test_extra_beat_not_asked_when_no_line_needs_evidence(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw, result = first_round(monkeypatch, fake_ai, needs=(), others={"i1": TRUSTED})
    assert result == "ready"
    assert request_row(aw.started)["status"] == "ready" and "extra" not in request_row(aw.started)["items"][0]
    assert session_row(aw.started)["status"] == "complete"
    assert fake_ai.calls[EXTRA_BEAT] == 0


def test_extra_beat_not_asked_when_a_line_failed(monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient) -> None:
    fake_ai.fail_next(ASSESS, AiUnavailable("down"))
    aw, result = first_round(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    assert result == "needs_human"
    assert request_row(aw.started)["status"] == "needs_human"
    assert session_row(aw.started)["status"] == "complete"  # nothing is left for the buyer to do
    assert fake_ai.calls[EXTRA_BEAT] == 0


def test_extra_beat_not_asked_over_the_daily_hard_cap(monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient) -> None:
    aw, result = first_round(
        monkeypatch,
        fake_ai,
        before_pipeline=lambda _started: monkeypatch.setenv("DAILY_COST_HARD_USD", "0.000001"),
    )
    assert result == "ready"
    assert request_row(aw.started)["status"] == "ready"
    assert session_row(aw.started)["status"] == "complete"
    assert fake_ai.calls[EXTRA_BEAT] == 0


def test_extra_beat_not_asked_when_the_session_has_under_a_minute_left(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw, result = first_round(
        monkeypatch,
        fake_ai,
        before_pipeline=lambda started: advance_to(fake_clock, _expires(started), seconds_before=59),
    )
    assert result == "ready" and fake_ai.calls[EXTRA_BEAT] == 0
    assert session_row(aw.started)["status"] == "complete"


def test_extra_beat_asked_when_the_session_has_a_minute_left(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(
        monkeypatch,
        fake_ai,
        before_pipeline=lambda started: advance_to(fake_clock, _expires(started), seconds_before=60),
    )
    assert session_row(aw.started)["status"] == "extra_pending"


@pytest.mark.parametrize("failure", ["raises", "error_answer", "no_template"])
def test_extra_beat_call_that_gives_no_beat_leaves_the_line_without_one(
    failure: str, monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    if failure == "raises":
        fake_ai.fail_next(EXTRA_BEAT, AiUnavailable("down"))
    elif failure == "error_answer":
        import json

        from app.schemas.generated import AiErrorResponse
        from tests.contract_schema import EXAMPLES

        body = json.loads((EXAMPLES / "valid" / "ai_error_response.timeout.json").read_text(encoding="utf-8"))
        fake_ai.fail_next(EXTRA_BEAT, AiErrorResponse.model_validate(body))
    else:
        fake_ai.extra_beat_reasons["i1"] = ExtraBeatReason.no_template
    aw, result = first_round(monkeypatch, fake_ai)
    assert result == "ready"  # the first round's verdict stands: the request is not lost
    row = request_row(aw.started)
    assert row["status"] == "ready" and "extra" not in row["items"][0]
    assert row["items"][0]["verdict"]["label"] == "need_more_evidence"
    assert session_row(aw.started)["status"] == "complete"


def test_extra_beat_numbers_follow_the_last_beat_without_a_gap(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    fake_ai.fail_next(EXTRA_BEAT, AiUnavailable("down"))  # the first line gets no beat
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    row, session = request_row(aw.started), session_row(aw.started)
    assert "extra" not in row["items"][0]
    assert row["items"][1]["extra"]["beat_index"] == 5  # 2 lines = 4 beats, so the first extra beat is the 5th
    assert [beat["index"] for beat in session["beats"]] == [1, 2, 3, 4, 5]
    assert [entry["item_id"] for entry in session["extra"]] == ["i2"]


def test_extra_beat_one_for_every_line_that_needs_evidence_in_line_order(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su", "Binh hoa"), needs=("i1", "i3"), others={"i2": TRUSTED})
    row, session = request_row(aw.started), session_row(aw.started)
    assert [entry["item_id"] for entry in session["extra"]] == ["i1", "i3"]
    assert [entry["beat"]["index"] for entry in session["extra"]] == [6, 7]  # 3 lines = 5 beats
    assert [item.get("extra", {}).get("beat_index") for item in row["items"]] == [6, None, 7]
    assert (row["label"], row["trust_score"]) == ("need_more_evidence", 55)
    assert [request.input.item_id for request in fake_ai.requests[EXTRA_BEAT]] == ["i1", "i3"]
    assert actions(aw.started).count("extra_beat_requested") == 2


def test_extra_beat_label_of_the_request_is_the_worst_of_the_first_round(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(
        monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1",), others={"i2": (VerdictLabel.suspected_fake, 20)}
    )
    row = request_row(aw.started)
    assert row["status"] == "awaiting_extra"
    assert (row["label"], row["trust_score"]) == ("suspected_fake", 20)


# --------------------------------------------------------------------------------- the second assessment


def _play_extra(started: Started) -> dict[str, Any]:
    response = play(started)
    assert response["statusCode"] == 200, response["body"]
    body: dict[str, Any] = json_body(response)
    return body


def test_extra_beat_reassessment_of_the_line_that_was_photographed(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1",), others={"i2": TRUSTED})
    started = aw.started
    assert _play_extra(started)["next"] == "done"
    assert trigger.invocations[-1] == {**pipeline_event(started), "reassess_item_ids": ["i1"]}
    assert request_row(started)["status"] == "assessing"

    aw.labels["i1"] = (VerdictLabel.trusted, 88)  # what the second look decides
    assert run_pipeline(started, reassess=["i1"]) == "ready"

    sent = [request.input for request in fake_ai.requests[ASSESS]]
    assert sorted(one.item_id for one in sent[:2]) == ["i1", "i2"]  # the first round, both lines
    again = sent[2]
    assert again.item_id == "i1"
    assert [beat.role.value for beat in again.beats][-1] == "extra"
    assert [beat.index for beat in again.beats][-1] == 5
    extra = again.beats[-1]
    assert [(a.attempt, a.outcome.value) for a in extra.attempts] == [(1, "pass")]
    assert fake_ai.calls[ASSESS] == 3  # two lines in the first round, one line again; i2 is not asked again

    row = request_row(started)
    assert row["status"] == "ready"
    assert row["items"][0]["verdict"]["label"] == "trusted" and row["items"][0]["label"] == "trusted"
    assert row["items"][1]["label"] == "trusted"
    assert (row["label"], row["trust_score"]) == ("trusted", 88)  # worked out from every line
    assert session_row(started)["status"] == "complete"
    assert "assessment_ready" in actions(started)


def test_extra_beat_is_never_asked_a_second_time(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert _play_extra(started)["next"] == "done"
    assert run_pipeline(started, reassess=["i1"]) == "ready"  # the new verdict is still need_more_evidence
    row = request_row(started)
    assert row["status"] == "ready" and row["label"] == "need_more_evidence"
    assert fake_ai.calls[EXTRA_BEAT] == 1  # only the first round asked
    assert session_row(started)["status"] == "complete"
    assert len(trigger.invocations) == 2  # the first round and the reassessment, nothing more


def test_extra_beat_a_failed_extra_beat_is_still_assessed_again(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_ai.beat_outcomes = deque([BeatCheckOutcome.fail, BeatCheckOutcome.fail])
    assert _play_extra(started)["next"] == "retry"
    assert _play_extra(started)["next"] == "done"  # failed on both tries: the beat closes, the line is `done`
    assert request_row(started)["items"][0]["extra"]["status"] == "done"
    assert trigger.invocations[-1]["reassess_item_ids"] == ["i1"]
    assert run_pipeline(started, reassess=["i1"]) == "ready"
    extra = fake_ai.requests[ASSESS][-1].input.beats[-1]
    assert extra.role.value == "extra" and extra.status.value == "failed"
    assert [(a.attempt, a.outcome.value) for a in extra.attempts] == [(1, "fail"), (2, "fail")]


def test_extra_beat_a_line_that_fails_again_keeps_the_first_verdict(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert _play_extra(started)["next"] == "done"
    before = request_row(started)["items"][0]["verdict"]
    fake_ai.fail_next(ASSESS, AiUnavailable("down"))
    assert run_pipeline(started, reassess=["i1"]) == "ready"  # not `needs_human`
    row = request_row(started)
    assert row["status"] == "ready"
    assert row["items"][0]["verdict"] == before and row["items"][0]["label"] == "need_more_evidence"
    assert "assessment_failed" in actions(started)
    assert session_row(started)["status"] == "complete"


def test_extra_beat_a_result_that_comes_after_the_reopen_is_dropped(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    from tests.extra_beat.helpers import reopen
    from tests.pipeline.helpers import steer

    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert _play_extra(started)["next"] == "done"
    before = request_row(started)["items"][0]["verdict"]

    def reopen_meanwhile(_request: object) -> None:
        reopen(started)

    steer(fake_ai, monkeypatch, labels={"i1": (VerdictLabel.trusted, 99)}, before=reopen_meanwhile)
    assert run_pipeline(started, reassess=["i1"]) == "stopped"
    row = request_row(started)
    assert row["status"] == "reopened"
    assert row["items"][0]["verdict"] == before  # the second look was thrown away


def test_extra_beat_reassessment_input_holds_the_extra_beat_and_the_closeup_it_is_compared_with(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    _play_extra(started)
    check = fake_ai.requests["check_beat"][-1].input
    assert check.role.value == "extra" and check.beat_index == 4
    assert [item.item_id for item in check.items] == ["i1"]
    assert check.compare_frame_key == closeup_key(started, "i1")
    assert check.frame_keys[0].startswith(f"frames/{started.shop.shop_id}/{started.request_id}/b4-a1-")


def test_extra_beat_bad_reassess_ids_in_the_event_go_to_the_seller_without_an_assessment(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    from app import pipeline

    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    calls = fake_ai.calls[ASSESS]
    for bad in ([], ["i11"], "i1", [1]):
        set_status(started, "assessing")
        event = {**pipeline_event(started), "reassess_item_ids": bad}
        assert pipeline.handler(event, None)["result"] == "needs_human"
        assert request_row(started)["status"] == "needs_human"  # not left in `assessing`
    assert fake_ai.calls[ASSESS] == calls


def test_extra_beat_bad_reassess_ids_leave_a_request_that_is_not_assessing_alone(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    from app import pipeline

    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    event = {**pipeline_event(started), "reassess_item_ids": ["i11"]}
    assert pipeline.handler(event, None)["result"] == "stopped"
    assert request_row(started)["status"] == "awaiting_extra"


def test_extra_beat_closing_the_first_round_retries_when_the_session_moved_meanwhile(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    """The write of the session carries `rev`: a write that lost the race is tried again, not forced over it."""
    real = db.dynamodb_client
    state = {"bumped": False}
    box: list[Started] = []

    class Bumping:
        def __init__(self, client: Any) -> None:
            self._client = client

        def transact_write_items(self, **kwargs: Any) -> Any:
            tables = {entry["Update"]["TableName"] for entry in kwargs["TransactItems"]}
            if not state["bumped"] and db.table_name("capture_sessions") in tables:
                state["bumped"] = True
                db.table("capture_sessions").update_item(
                    Key={"request_id": box[0].request_id},
                    UpdateExpression="ADD rev :one",
                    ExpressionAttributeValues={":one": 1},
                )
            return self._client.transact_write_items(**kwargs)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._client, name)

    def install(started: Started) -> None:
        box.append(started)
        monkeypatch.setattr(db, "dynamodb_client", lambda: Bumping(real()))

    aw, result = first_round(monkeypatch, fake_ai, needs=(), others={"i1": TRUSTED}, before_pipeline=install)
    assert result == "ready" and state["bumped"]
    assert request_row(aw.started)["status"] == "ready"
    assert session_row(aw.started)["status"] == "complete"


def test_extra_beat_a_failed_start_after_the_last_first_beat_completes_the_session(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    from app import capture_session
    from tests.capture.helpers import make_shop, play_all, start

    class Broken:
        def start(self, shop_id: str, request_id: str) -> None:
            raise RuntimeError("boom")

    monkeypatch.setattr(capture_session, "get_pipeline_trigger", lambda *_: Broken())
    started = start(make_shop(("Coc su",)))
    assert play_all(started)[-1]["next"] == "done"
    assert request_row(started)["status"] == "needs_human"
    assert session_row(started)["status"] == "complete"  # not left in `assessing`


def test_extra_beat_buyer_session_while_the_first_round_runs(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    from tests.capture.helpers import make_shop, play_all, start

    started = start(make_shop(("Coc su",)))
    play_all(started)
    assert trigger.invocations == [pipeline_event(started)]  # no `reassess_item_ids` on the first run
    assert session_row(started)["status"] == "assessing"
    response = get_session(started)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert body["status"] == "assessing" and "server_now" in body
    assert body["current_beat"] is None
    assert_matches_schema("buyer_session", body)
    for path, status in (("/api/buyer/session/beats/next", 409), ("/api/buyer/session/handoff", 409)):
        answer = buyer_call(
            "POST", path, body={"camera_ready": True} if path.endswith("next") else None, cookie=started.cookie
        )
        assert answer["statusCode"] == status and json_body(answer)["error"]["code"] == "session_complete"
    assert detail(started)["status"] == "assessing"
    assert run_pipeline(started) == "ready"  # no invitation (the default `trusted` verdict): the session completes
    assert session_row(started)["status"] == "complete"
    assert db.get_item("requests", {"shop_id": started.shop.shop_id, "request_id": started.request_id}) is not None
