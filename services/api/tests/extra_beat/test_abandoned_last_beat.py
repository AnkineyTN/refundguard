"""F1: the buyer lets the last beat run out. What does the seller's page (14) show, and can the seller decide (15)?

The scenario of the test on prod (02/12): one line, a physical damage complaint, beats 1 and 2 pass, beat 3 is left to
run out. Two ways the buyer's side can go:

- (i) the web calls (24) after every run-out, as `CapturePage` does: beat 3 closes `late` twice and fails, the session
  goes to `assessing` and the pipeline runs (the AI answers `need_more_evidence`);
- (ii) the buyer leaves after beat 3 shows and never calls again: the session stays `open` until it expires.

Each test checks the status that (14) returns and that (15) takes a decision on a request that has a verdict.
"""

from __future__ import annotations

import pytest

from app import db
from app.ai_client import FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import ExtraBeatReason
from tests.capture.helpers import Started
from tests.events import error_code, json_body
from tests.extra_beat.helpers import (
    NEED,
    decide,
    detail,
    get_session,
    make_shop,
    many_lines,
    next_beat,
    play,
    request_row,
    run_pipeline,
    seller_list,
    session_row,
    start,
)
from tests.fake_clock import FakeClock
from tests.pipeline.helpers import steer

pytestmark = pytest.mark.usefixtures("_moto")

EXTRA_WINDOW_S = 10 * 60


def _abandon_beat_3(started: Started, fake_clock: FakeClock, *, call_after_each: bool) -> None:
    """Beats 1 and 2 pass, beat 3 is shown and left to run out. With `call_after_each` the buyer's page asks for the
    next beat after each run-out (what `CapturePage` does); without it the buyer goes away after beat 3 is shown."""
    play(started)
    play(started)
    shown = next_beat(started)
    assert shown["statusCode"] == 200 and json_body(shown)["index"] == 3
    if not call_after_each:
        return
    fake_clock.advance(26)
    retake = next_beat(started)  # attempt 1 is recorded `late`; the retake of beat 3 is shown
    assert retake["statusCode"] == 200 and json_body(retake)["attempt"] == 2
    fake_clock.advance(26)
    last = next_beat(started)  # attempt 2 is `late` too: beat 3 failed and the session is over
    assert last["statusCode"] == 409 and error_code(last) == "session_complete"


@pytest.fixture
def one_line() -> Started:
    return start(make_shop(many_lines(1)))


# ---------------------------------------------------------------------------------- (i) the web asks again


def test_i_beat_3_fails_and_the_hard_rule_closes_the_request_ready_with_the_label(
    one_line: Started, fake_clock: FakeClock, fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real AI never invites an extra beat after a failed challenge (`hard_rule`): the request is `ready`."""
    _abandon_beat_3(one_line, fake_clock, call_after_each=True)
    steer(fake_ai, monkeypatch, labels={"i1": NEED})
    fake_ai.extra_beat_reasons["i1"] = ExtraBeatReason.hard_rule
    assert run_pipeline(one_line) == "ready"
    body = detail(one_line)
    assert body["status"] == "ready"
    assert body["items"][0]["label"] == "need_more_evidence"
    assert body["items"][0].get("extra_beat") is None
    assert [b["status"] for b in session_row(one_line)["beats"]] == ["passed", "passed", "failed"]
    answer = decide(one_line)
    assert answer["statusCode"] == 200, answer["body"]
    assert json_body(answer)["items"][0]["decision"]["decision"] == "refund"


def test_i_with_an_extra_beat_offered_and_not_taken_the_request_ends_ready_with_the_label(
    one_line: Started, fake_clock: FakeClock, fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The phase of the extra beat is entered (the fake AI offers a beat) and the buyer does not take it: 10 minutes
    later (14) reads the request already `ready`, with the first round's label and the extra beat `expired`."""
    _abandon_beat_3(one_line, fake_clock, call_after_each=True)
    steer(fake_ai, monkeypatch, labels={"i1": NEED})
    assert run_pipeline(one_line) == "awaiting_extra"
    waiting = detail(one_line)
    assert waiting["status"] == "awaiting_extra" and waiting["items"][0]["label"] == "need_more_evidence"
    fake_clock.advance(EXTRA_WINDOW_S + 1)
    body = detail(one_line)
    assert body["status"] == "ready"
    assert body["items"][0]["label"] == "need_more_evidence"
    assert body["items"][0]["extra_beat"]["status"] == "expired"
    assert [entry["status"] for entry in seller_list(one_line)["items"]] == ["ready"]
    answer = decide(one_line, decision="reject")
    assert answer["statusCode"] == 200, answer["body"]


# ----------------------------------------------------------------------------- (ii) the buyer walks away


def test_ii_the_buyer_walks_away_and_the_seller_reads_first_without_a_verdict(
    one_line: Started, fake_clock: FakeClock
) -> None:
    """No call of the buyer after beat 3 shows. The seller's (14) alone does not touch the session, so 31 minutes later
    it still reads `capturing`, with no label (nothing has been assessed). (15) is `409 invalid_state`."""
    _abandon_beat_3(one_line, fake_clock, call_after_each=False)
    fake_clock.advance(31 * 60)
    body = detail(one_line)
    assert body["status"] == "capturing"
    assert body["items"][0].get("label") is None
    answer = decide(one_line)
    assert answer["statusCode"] == 409 and error_code(answer) == "invalid_state"


def test_ii_the_buyer_walks_away_and_any_buyer_call_expires_the_request(
    one_line: Started, fake_clock: FakeClock
) -> None:
    """Any buyer call after the 30 minutes (here `GET /api/buyer/session`, the page being reopened) marks the session
    `expired` and the request `capture_expired`: no verdict, no label, the pipeline never ran."""
    _abandon_beat_3(one_line, fake_clock, call_after_each=False)
    fake_clock.advance(31 * 60)
    assert get_session(one_line)["statusCode"] == 410
    body = detail(one_line)
    assert body["status"] == "capture_expired"
    assert body["items"][0].get("label") is None
    assert [beat["index"] for beat in body["capture"]] == [1, 2, 3]
    answer = decide(one_line)
    assert answer["statusCode"] == 409 and error_code(answer) == "invalid_state"


def test_ii_the_pipeline_never_starts_when_the_buyer_walks_away(
    one_line: Started, fake_clock: FakeClock, trigger: RecordingPipelineTrigger
) -> None:
    _abandon_beat_3(one_line, fake_clock, call_after_each=False)
    assert trigger.invocations == []


# ------------------------------------------------------------------------ (F1) a verdict decides, whatever the status


def _set_status(started: Started, status: str) -> None:
    db.table("requests").update_item(
        Key={"shop_id": started.shop.shop_id, "request_id": started.request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": status},
    )


def _assessed_then(
    started: Started, fake_clock: FakeClock, fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    """Beat 3 fails, the assessment writes its verdict, then the status is forced to `status`. No path of the code
    writes `capture_expired` after a verdict today; the seller's rule (AGENTS.md rule 11) must not depend on how a
    request with a verdict came to be in some status."""
    _abandon_beat_3(started, fake_clock, call_after_each=True)
    steer(fake_ai, monkeypatch, labels={"i1": NEED})
    fake_ai.extra_beat_reasons["i1"] = ExtraBeatReason.hard_rule
    assert run_pipeline(started) == "ready"
    _set_status(started, status)


def test_f1_a_capture_expired_request_with_a_verdict_takes_a_decision(
    one_line: Started, fake_clock: FakeClock, fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assessed_then(one_line, fake_clock, fake_ai, monkeypatch, "capture_expired")
    assert detail(one_line)["status"] == "capture_expired"
    answer = decide(one_line, decision="request_more_evidence")
    assert answer["statusCode"] == 200, answer["body"]
    body = json_body(answer)
    assert body["status"] == "capture_expired"  # a decision does not change the status of the request
    assert body["items"][0]["decision"]["decision"] == "request_more_evidence"
    assert request_row(one_line)["decision_rounds"] == 1  # one email record, written with the decision


@pytest.mark.parametrize("status", ["reopened", "capturing", "assessing"])
def test_f1_the_other_statuses_keep_refusing_a_decision(
    one_line: Started, fake_clock: FakeClock, fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    _assessed_then(one_line, fake_clock, fake_ai, monkeypatch, status)
    answer = decide(one_line)
    assert answer["statusCode"] == 409 and error_code(answer) == "invalid_state"
