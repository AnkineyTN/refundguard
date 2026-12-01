"""Cited request ids and reply drafts (B6a3): only ids a tool of this question returned, drafts from the stored text."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from app import assistant, db
from app.accounts import shop_url
from app.ai_client import FakeAiClient
from app.assistant import DROPPED_IDS_VI
from app.replies import drafts_for_seller
from tests.assistant.conftest import (
    LoopClock,
    answer_step,
    ask,
    get_call,
    list_call,
    ok,
    request_with,
    script,
    tools_step,
)
from tests.inbox.conftest import Line, build_request
from tests.seller_helpers import Seller

GHOST = "01KB9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z"  # a well formed id that no tool result holds


def test_a_wrong_id_earns_one_round_to_correct_it_with_the_rejected_ids(seller: Seller, fake_ai: FakeAiClient) -> None:
    mine = request_with(seller)
    script(
        fake_ai,
        tools_step(get_call(mine.request_id)),
        answer_step("Sai mã.", cited=[GHOST]),
        answer_step("Đúng mã.", cited=[mine.request_id]),
    )
    reply = ok(ask(seller))
    assert fake_ai.calls["assistant"] == 3
    correction = fake_ai.requests["assistant"][2].input
    assert correction.rejected_request_ids == [GHOST] and correction.rounds_left == 0
    assert len(correction.steps) == 1  # the steps of the question are kept
    assert reply["answer_vi"] == "Đúng mã." and reply["cited_request_ids"] == [mine.request_id]


def test_an_id_that_stays_wrong_is_dropped_with_its_drafts_and_a_sentence_says_so(
    seller: Seller, fake_ai: FakeAiClient
) -> None:
    mine = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    wrong = [(GHOST, "i1", "reject")]
    drafts = [*wrong, (mine.request_id, "i1", "refund")]
    script(
        fake_ai,
        tools_step(get_call(mine.request_id)),
        answer_step("Hồ sơ này ổn.", cited=[mine.request_id, GHOST], drafts=drafts),
        answer_step("Hồ sơ này ổn.", cited=[mine.request_id, GHOST], drafts=drafts),
    )
    reply = ok(ask(seller))
    assert fake_ai.calls["assistant"] == 3  # one correction round, not more
    assert reply["cited_request_ids"] == [mine.request_id]
    assert [draft["request_id"] for draft in reply["drafts"]] == [mine.request_id]
    assert reply["answer_vi"] == f"Hồ sơ này ổn. {DROPPED_IDS_VI}"
    assert GHOST not in str(reply)


def test_the_id_of_a_request_of_another_shop_is_dropped(
    seller: Seller, other_seller: Seller, fake_ai: FakeAiClient
) -> None:
    request_with(seller)
    theirs = request_with(other_seller)
    script(
        fake_ai,
        tools_step(list_call(), get_call(theirs.request_id)),
        answer_step("Xem hồ sơ kia.", cited=[theirs.request_id], drafts=[(theirs.request_id, "i1", "refund")]),
        answer_step("Xem hồ sơ kia.", cited=[theirs.request_id], drafts=[(theirs.request_id, "i1", "refund")]),
    )
    reply = ok(ask(seller))
    assert reply["cited_request_ids"] == [] and reply["drafts"] == []
    assert reply["answer_vi"].endswith(DROPPED_IDS_VI)
    assert theirs.request_id not in str(reply)


def test_ids_of_a_list_result_may_be_cited_and_a_repeated_id_is_cited_once(
    seller: Seller, fake_ai: FakeAiClient
) -> None:
    mine = request_with(seller)
    script(fake_ai, tools_step(list_call()), answer_step("Đây.", cited=[mine.request_id, mine.request_id]))
    reply = ok(ask(seller))
    assert fake_ai.calls["assistant"] == 2  # nothing to correct
    assert reply["cited_request_ids"] == [mine.request_id]
    assert DROPPED_IDS_VI not in reply["answer_vi"]


def test_an_id_of_an_earlier_question_is_not_enough(seller: Seller, fake_ai: FakeAiClient) -> None:
    mine = request_with(seller)  # it exists, but this question's tools never returned it
    script(
        fake_ai,
        answer_step("Nhớ mã cũ.", cited=[mine.request_id]),
        answer_step("Vẫn mã cũ.", cited=[mine.request_id]),
    )
    reply = ok(ask(seller, history=[{"role": "assistant", "text": f"Mã {mine.request_id}"}]))
    assert reply["cited_request_ids"] == [] and reply["answer_vi"].endswith(DROPPED_IDS_VI)


def test_no_correction_round_opens_after_18_seconds(
    seller: Seller, fake_ai: FakeAiClient, loop_clock: LoopClock
) -> None:
    mine = request_with(seller)

    def late_wrong(_: Any) -> Any:
        loop_clock.t = 19.0
        return answer_step("Muộn.", cited=[GHOST])

    script(fake_ai, tools_step(get_call(mine.request_id)), late_wrong, answer_step("Không dùng."))
    reply = ok(ask(seller))
    assert fake_ai.calls["assistant"] == 2
    assert reply["cited_request_ids"] == [] and reply["answer_vi"] == f"Muộn. {DROPPED_IDS_VI}"


def test_a_correction_round_given_up_keeps_the_first_answer_without_its_wrong_ids(
    seller: Seller, fake_ai: FakeAiClient, loop_clock: LoopClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = request_with(seller)
    release = threading.Event()
    monkeypatch.setattr(assistant, "GIVE_UP_AFTER_S", 18.05)  # the correction round may last 0.05 s

    def first_answer(_: Any) -> Any:
        loop_clock.t = 18.0  # still allowed to open a correction round
        return answer_step("Câu đầu.", cited=[mine.request_id, GHOST])

    def hangs(_: Any) -> Any:
        release.wait(10)
        return answer_step("Quá muộn.", cited=[mine.request_id])

    script(fake_ai, tools_step(get_call(mine.request_id)), first_answer, hangs)
    try:
        reply = ok(ask(seller))
    finally:
        release.set()
    assert fake_ai.calls["assistant"] == 3
    assert fake_ai.requests["assistant"][2].input.rejected_request_ids == [GHOST]
    assert reply["answer_vi"] == f"Câu đầu. {DROPPED_IDS_VI}"
    assert reply["cited_request_ids"] == [mine.request_id]
    assert [step["tool"] for step in reply["steps"]] == ["get_request"]


# ----------------------------------------------------------------------------------------------- drafts


def test_a_draft_is_the_stored_reply_draft_with_the_shop_link_never_text_from_the_model(
    seller: Seller, fake_ai: FakeAiClient
) -> None:
    built = build_request(
        seller, lines=[Line(label="suspected_fake", score=22, verdict=True), Line(group="not_verifiable")]
    )
    stored = db.get_item("requests", {"shop_id": built.shop_id, "request_id": built.request_id})
    assert stored is not None
    expected = drafts_for_seller(stored["items"][0]["verdict"]["reply_drafts"], built.shop_id)
    assert expected is not None
    asked = [
        (built.request_id, "i1", "request_more_evidence"),
        (built.request_id, "i1", "refund"),
        (built.request_id, "i2", "reject"),  # group (c): no conclusion, no draft
        (built.request_id, "i9", "reject"),  # not a line of the request
    ]
    script(
        fake_ai,
        tools_step(get_call(built.request_id)),
        answer_step("Soạn sẵn cho bạn.", cited=[built.request_id], drafts=asked[:3]),
    )
    reply = ok(ask(seller))
    assert [(d["item_id"], d["decision"]) for d in reply["drafts"]] == [
        ("i1", "request_more_evidence"),
        ("i1", "refund"),
    ]
    assert reply["drafts"][0]["text_vi"] == expected["request_more_evidence"]
    assert reply["drafts"][0]["text_vi"].endswith(f" Link: {shop_url(built.shop_id)}")
    assert reply["drafts"][1]["text_vi"] == expected["refund"]
    assert fake_ai.requests["assistant"][1].input.steps  # the model got the tool result, and no draft text anywhere
    assert "text_vi" not in str(fake_ai.requests["assistant"][1].model_dump())

    script(
        fake_ai,
        tools_step(get_call(built.request_id)),
        answer_step("Soạn sẵn.", cited=[built.request_id], drafts=[asked[3]]),
    )
    assert ok(ask(seller))["drafts"] == []


def test_asking_for_a_draft_changes_nothing_stored(seller: Seller, fake_ai: FakeAiClient) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    before = db.get_item("requests", {"shop_id": built.shop_id, "request_id": built.request_id})
    script(
        fake_ai,
        tools_step(get_call(built.request_id)),
        answer_step("Soạn.", cited=[built.request_id], drafts=[(built.request_id, "i1", "request_more_evidence")]),
    )
    ok(ask(seller))
    assert db.get_item("requests", {"shop_id": built.shop_id, "request_id": built.request_id}) == before
