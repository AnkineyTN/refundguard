"""The seller and the extra beat (A7a3): a decision or a reopen while the buyer is asked to photograph more."""

from __future__ import annotations

from typing import Any

import pytest
from boto3.dynamodb.conditions import Key

from app import db
from app.ai_client import FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from tests.capture.helpers import Started, complete, order_row, put_frames
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.extra_beat.helpers import (
    TRUSTED,
    actions,
    decide,
    detail,
    get_session,
    next_beat,
    play,
    reopen,
    request_row,
    run_pipeline,
    session_row,
    to_awaiting,
)

pytestmark = pytest.mark.usefixtures("_moto")

OPENED = "Sản phẩm được mở lại để người mua gửi yêu cầu mới."


def _buyer_is_told_it_is_over(started: Started) -> None:
    for answer in (next_beat(started), complete(started, 4, 1)):
        assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"
    assert json_body(get_session(started))["status"] == "complete"


def test_extra_beat_decision_while_waiting_ends_the_phase(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    response = decide(started, "i1", "request_more_evidence")
    assert response["statusCode"] == 200, response["body"]
    body = json_body(response)
    assert_matches_schema("request_detail", body)

    assert body["status"] == "ready" and "extra_deadline_at" not in body
    assert body["items"][0]["decision"]["decision"] == "request_more_evidence"
    assert body["items"][0]["extra_beat"]["status"] == "cancelled"
    assert body["items"][0]["verdict"]["label"] == "need_more_evidence"  # the first round's verdict stands
    assert session_row(started)["status"] == "complete"
    assert {"decision_recorded", "extra_beat_cancelled"} <= set(actions(started))
    assert len(trigger.invocations) == 1  # nothing is assessed again
    _buyer_is_told_it_is_over(started)


def test_extra_beat_decision_cancels_the_beat_the_buyer_is_taking(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert next_beat(started)["statusCode"] == 200  # the buyer has the beat on screen
    put_frames(started, 4, 1)
    assert decide(started)["statusCode"] == 200  # the seller decides while the frames go up
    answer = complete(started, 4, 1)
    assert answer["statusCode"] == 409 and error_code(answer) == "session_complete"  # not a 500
    assert request_row(started)["status"] == "ready"
    assert request_row(started)["items"][0]["extra"]["status"] == "cancelled"
    assert next_beat(started)["statusCode"] == 409


def test_extra_beat_decision_keeps_the_first_verdict_of_a_line_that_was_already_photographed(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    assert json_body(play(started))["next"] == "next_beat"  # i1 photographed
    response = decide(started, "i2", "reject")
    assert response["statusCode"] == 200, response["body"]
    row = request_row(started)
    assert row["status"] == "ready"  # not `assessing`: the seller decided before the second look
    assert [item["extra"]["status"] for item in row["items"]] == ["done", "cancelled"]
    assert all(item["verdict"]["label"] == "need_more_evidence" for item in row["items"])
    assert actions(started).count("extra_beat_cancelled") == 1
    assert len(trigger.invocations) == 1


def test_extra_beat_decision_after_the_buyer_finished_waits_for_the_new_verdict(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert json_body(play(started))["next"] == "done"
    answer = decide(started)
    assert answer["statusCode"] == 409 and error_code(answer) == "invalid_state"  # `assessing`
    aw.labels["i1"] = TRUSTED
    assert run_pipeline(started, reassess=["i1"]) == "ready"
    assert decide(started)["statusCode"] == 200  # an ordinary decision on a `ready` request


def test_extra_beat_decision_is_taken_by_the_row_when_the_switch_was_turned_off(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    monkeypatch.setenv("EXTRA_BEAT_ENABLED", "false")  # a phase that began always ends
    response = decide(started, "i1", "reject")
    assert response["statusCode"] == 200, response["body"]
    row = request_row(started)
    assert row["status"] == "ready"
    assert row["items"][0]["extra"]["status"] == "cancelled"
    assert session_row(started)["status"] == "complete"


def test_extra_beat_decision_that_names_a_wrong_line_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    answer = decide(started, "i7")
    assert answer["statusCode"] == 400 and error_code(answer) == "validation_failed"
    assert request_row(started)["status"] == "awaiting_extra"
    assert session_row(started)["status"] == "extra_pending"


def test_extra_beat_decision_request_more_evidence_also_opens_the_line_in_the_same_transaction(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    """C2h: the phase ends as way (c) and the line is opened, both in one `TransactWriteItems`."""
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1",), others={"i2": TRUSTED})
    started = aw.started
    assert order_row(started.shop)["active_requests"] == {"i1": started.request_id, "i2": started.request_id}
    client = db.dynamodb_client()
    sent: list[int] = []

    class Spy:
        def transact_write_items(self, **kwargs: Any) -> Any:
            sent.append(len(kwargs["TransactItems"]))
            return client.transact_write_items(**kwargs)

        def __getattr__(self, name: str) -> Any:
            return getattr(client, name)

    monkeypatch.setattr(db, "dynamodb_client", lambda: Spy())
    response = decide(started, "i1", "request_more_evidence")
    assert response["statusCode"] == 200, response["body"]
    body = json_body(response)
    assert body["status"] == "ready"  # not `reopened`
    assert body["items"][0]["extra_beat"]["status"] == "cancelled"
    assert session_row(started)["status"] == "complete"
    assert order_row(started.shop)["active_requests"] == {"i2": started.request_id}
    assert sent == [3]  # session, request and order in one transaction
    assert sum(OPENED in line for line in _decision_lines(started)) == 1


def _decision_lines(started: Started) -> list[str]:
    page = db.table("audit_log").query(KeyConditionExpression=Key("request_id").eq(started.request_id))
    return [str(row["detail_vi"]) for row in page["Items"] if row["action"] == "decision_recorded"]


def test_extra_beat_reopen_while_waiting_ends_the_phase(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert order_row(started.shop)["active_requests"] == {"i1": started.request_id}
    response = reopen(started)
    assert response["statusCode"] == 200, response["body"]
    body = json_body(response)
    assert_matches_schema("request_detail", body)
    assert body["status"] == "reopened"
    assert body["items"][0]["extra_beat"]["status"] == "cancelled"
    assert session_row(started)["status"] == "complete"
    assert order_row(started.shop)["active_requests"] == {}  # the line is free for a new request
    assert {"request_reopened", "extra_beat_cancelled"} <= set(actions(started))
    assert len(trigger.invocations) == 1
    again = reopen(started)
    assert again["statusCode"] == 409 and error_code(again) == "invalid_state"


def test_extra_beat_reopen_while_the_second_look_runs(monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient) -> None:
    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    assert json_body(play(started))["next"] == "done"
    assert reopen(started)["statusCode"] == 200  # `assessing` -> `reopened`; the phase had ended already
    assert request_row(started)["status"] == "reopened"
    assert run_pipeline(started, reassess=["i1"]) == "skipped"  # a reopened request is never assessed again
    assert detail(started)["status"] == "reopened"


def test_extra_beat_the_other_shop_cannot_decide_or_reopen(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, call, make_seller

    aw = to_awaiting(monkeypatch, fake_ai)
    started = aw.started
    other = make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")
    for method, path, body in (
        ("POST", f"/api/seller/requests/{started.request_id}/decision", {"items": []}),
        ("POST", f"/api/seller/requests/{started.request_id}/reopen", None),
        ("GET", f"/api/seller/requests/{started.request_id}", None),
    ):
        answer = call(method, path, body=body, cookie=other.cookie)
        assert answer["statusCode"] in (400, 404)
    assert request_row(started)["status"] == "awaiting_extra"
    assert db.get_item("capture_sessions", {"request_id": started.request_id}) is not None
