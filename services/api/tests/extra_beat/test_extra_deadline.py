"""The 10 minutes of the extra beat (A7a3): the server's clock ends the phase when somebody reads, whoever that is.

There is no background job: every test here moves the fake clock past `extra_deadline_at` and then makes ONE read, and
that read must find the phase already ended.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import pytest

from app import db, inbox
from app.ai_client import ASSESS, FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from tests.capture.helpers import Started, complete, upload_urls
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.extra_beat.helpers import (
    FAKE,
    NEED,
    TRUSTED,
    actions,
    advance_to,
    buyer_call,
    deadline_of,
    detail,
    get_session,
    make_shop,
    next_beat,
    play,
    play_all,
    request_row,
    run_pipeline,
    seller_list,
    session_row,
    start,
    to_awaiting,
)
from tests.fake_clock import FakeClock
from tests.pipeline.helpers import steer

pytestmark = pytest.mark.usefixtures("_moto")


def _list_reader(started: Started) -> None:
    body = seller_list(started)
    assert all(entry["status"] != "awaiting_extra" for entry in body["items"])


def _detail_reader(started: Started) -> None:
    body = detail(started)
    assert body["status"] == "ready" and "extra_deadline_at" not in body
    assert body["items"][0]["extra_beat"]["status"] == "expired"


def _session_reader(started: Started) -> None:
    response = get_session(started)
    assert response["statusCode"] == 200 and json_body(response)["status"] == "complete"


def _next_reader(started: Started) -> None:
    answer = next_beat(started)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"


def _upload_reader(started: Started) -> None:
    assert upload_urls(started, 4)["statusCode"] == 410


def _complete_reader(started: Started) -> None:
    answer = complete(started, 4, 1)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"


def _handoff_reader(started: Started) -> None:
    answer = buyer_call("POST", "/api/buyer/session/handoff", cookie=started.cookie)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"


READERS: dict[str, Callable[[Started], None]] = {
    "seller_list": _list_reader,
    "seller_detail": _detail_reader,
    "buyer_session": _session_reader,
    "buyer_next": _next_reader,
    "buyer_upload_urls": _upload_reader,
    "buyer_complete": _complete_reader,
    "buyer_handoff": _handoff_reader,
}


@pytest.mark.parametrize("reader", sorted(READERS))
def test_extra_beat_deadline_ends_the_phase_for_whoever_reads_first(
    reader: str,
    monkeypatch: pytest.MonkeyPatch,
    fake_ai: FakeAiClient,
    fake_clock: FakeClock,
    trigger: RecordingPipelineTrigger,
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance(600)  # exactly `extra_deadline_at`: `now >= deadline` is over

    READERS[reader](started)

    row = request_row(started)
    assert row["status"] == "ready"
    assert row["items"][0]["extra"]["status"] == "expired"
    assert row["items"][0]["label"] == "need_more_evidence"  # the line keeps "Cần thêm bằng chứng"
    assert row["items"][0]["verdict"]["label"] == "need_more_evidence"
    assert (row["label"], row["trust_score"]) == ("need_more_evidence", 55)
    assert session_row(started)["status"] == "complete"
    assert actions(started).count("extra_beat_expired") == 1
    assert len(trigger.invocations) == 1  # nothing was photographed: no second assessment
    # Reading again, from the other side, changes nothing and writes nothing more.
    assert detail(started)["status"] == "ready"
    assert actions(started).count("extra_beat_expired") == 1


def test_extra_beat_before_the_deadline_the_request_is_still_waiting(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    fake_clock.advance(599)
    body = detail(started)
    assert_matches_schema("request_detail", body)
    assert body["status"] == "awaiting_extra"
    assert body["extra_deadline_at"].startswith("2026-11-29T08:10:00")
    item = body["items"][0]
    assert item["extra_beat"] == {"status": "pending", "target_signal": "damage_consistency", "beat_index": 4}
    assert item["label"] == "need_more_evidence" and item["verdict"] is not None
    assert body["capture"][-1]["role"] == "extra" and body["capture"][-1]["status"] == "pending"
    assert body["label"] == "need_more_evidence" and body["trust_score"] == 55
    listed = seller_list(started, status="awaiting_extra")
    assert [entry["request_id"] for entry in listed["items"]] == [started.request_id]
    assert session_row(started)["status"] == "extra_pending"


def test_extra_beat_a_line_that_was_photographed_is_assessed_again_when_the_time_runs_out(
    monkeypatch: pytest.MonkeyPatch,
    fake_ai: FakeAiClient,
    fake_clock: FakeClock,
    trigger: RecordingPipelineTrigger,
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    assert json_body(play(started))["next"] == "next_beat"  # i1 photographed; i2 is not
    fake_clock.advance(601)

    body = detail(started)  # the seller's read ends the phase
    assert body["status"] == "assessing"
    assert [item["extra_beat"]["status"] for item in body["items"]] == ["done", "expired"]
    assert trigger.invocations[-1]["reassess_item_ids"] == ["i1"]
    assert session_row(started)["status"] == "complete"
    assert actions(started).count("extra_beat_expired") == 1

    aw.labels["i1"] = TRUSTED
    assert run_pipeline(started, reassess=["i1"]) == "ready"
    row = request_row(started)
    assert [item["label"] for item in row["items"]] == ["trusted", "need_more_evidence"]  # i2 keeps its label
    assert (row["label"], row["trust_score"]) == ("need_more_evidence", 55)
    assert fake_ai.calls[ASSESS] == 3  # two in the first round, i1 again, i2 not


def test_extra_beat_deadline_cannot_be_later_than_the_end_of_the_session(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(
        monkeypatch,
        fake_ai,
        before_pipeline=lambda started: advance_to(
            fake_clock, datetime.fromisoformat(str(session_row(started)["expires_at"])), seconds_before=120
        ),
    )
    started = aw.started
    assert deadline_of(started) == datetime.fromisoformat(str(session_row(started)["expires_at"]))
    fake_clock.advance(119)
    assert detail(started)["status"] == "awaiting_extra"
    fake_clock.advance(1)  # the session is over, and so is the invitation
    assert detail(started)["status"] == "ready"
    assert request_row(started)["items"][0]["extra"]["status"] == "expired"


def test_extra_beat_inbox_sorts_a_waiting_request_by_its_label(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    shop = make_shop(("Coc su", "Dia su", "Binh hoa", "Chen su"))
    sent: list[Started] = []
    for item_ids in (["i1"], ["i2"], ["i3", "i4"]):
        sent.append(start(shop, item_ids))
        fake_clock.advance(1)  # a request id sorts by its millisecond: `start` finds the newest one
    for started in sent:
        play_all(started)
    steer(fake_ai, monkeypatch, labels={"i1": TRUSTED, "i2": NEED, "i3": NEED, "i4": FAKE})
    assert [run_pipeline(started) for started in sent] == ["ready", "awaiting_extra", "awaiting_extra"]

    listed = seller_list(sent[0])
    by_id = {entry["request_id"]: entry for entry in listed["items"]}
    assert by_id[sent[2].request_id]["label"] == "suspected_fake"  # the worst label of the lines
    assert by_id[sent[1].request_id]["status"] == "awaiting_extra"
    # suspected_fake (waiting) first, then need_more_evidence (waiting), then trusted (ready).
    assert [entry["request_id"] for entry in listed["items"]] == [
        sent[2].request_id,
        sent[1].request_id,
        sent[0].request_id,
    ]


def test_extra_beat_inbox_waiting_request_without_a_label_keeps_its_own_rank() -> None:
    rank = inbox._sort_rank
    assert rank("awaiting_extra", None) == 6
    assert rank("awaiting_extra", "suspected_fake") == rank("ready", "suspected_fake")
    assert rank("awaiting_extra", "need_more_evidence") == rank("ready", "need_more_evidence")
    assert rank("awaiting_extra", "trusted") == rank("ready", "trusted")


def test_extra_beat_the_flag_is_not_needed_to_end_a_phase_that_began(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    monkeypatch.setenv("EXTRA_BEAT_ENABLED", "false")  # somebody turned the switch off in the meantime
    fake_clock.advance(601)
    assert detail(started)["status"] == "ready"
    assert db.get_item("capture_sessions", {"request_id": started.request_id}) is not None
    assert session_row(started)["status"] == "complete"
