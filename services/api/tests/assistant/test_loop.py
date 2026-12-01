"""The loop of endpoint 32 (B6a3): rounds, wrong arguments, and the clock (18 s and 24 s)."""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import Any

from app import clock, cost, db
from app.ai_client import FakeAiClient
from app.assistant_tools import Tools
from app.schemas.generated import (
    AiAssistantRequest,
    AssistantGetRequestData,
    AssistantListData,
    AssistantStatsData,
    AssistantTool,
    AssistantToolCall,
    AssistantToolErrorCode,
)
from tests.assistant.conftest import (
    LoopClock,
    answer_step,
    ask,
    counter,
    get_call,
    list_call,
    ok,
    request_with,
    script,
    stats_call,
    tools_step,
)
from tests.events import error_code
from tests.fake_clock import FakeClock
from tests.seller_helpers import Seller


def rounds_left_of(fake_ai: FakeAiClient) -> list[int]:
    return [request.input.rounds_left for request in fake_ai.requests["assistant"]]


# ----------------------------------------------------------------------------------------------- rounds


def test_a_question_answered_in_one_round_calls_the_function_once(seller: Seller, fake_ai: FakeAiClient) -> None:
    script(fake_ai, answer_step("Chào bạn."))
    reply = ok(ask(seller, "  Chào trợ lý  ", history=[{"role": "user", "text": "Hi"}]))
    assert reply["answer_vi"] == "Chào bạn." and reply["steps"] == [] and reply["cited_request_ids"] == []
    assert fake_ai.calls["assistant"] == 1
    sent = fake_ai.requests["assistant"][0].input
    assert sent.rounds_left == 4 and sent.steps == [] and sent.rejected_request_ids == []
    assert sent.message == "Chào trợ lý"  # trimmed
    assert [(turn.role.value, turn.text) for turn in sent.history] == [("user", "Hi")]
    assert sent.today.isoformat() == "2026-11-29"  # 08:00 UTC is 15:00 in Vietnam


def test_today_follows_the_vietnam_date_late_in_the_utc_day(
    seller: Seller, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    fake_clock.advance(17 * 3600)  # 01:00 UTC on the 30th is 08:00 in Vietnam the same day; 17:00+8h = 01:00 UTC
    script(fake_ai, answer_step())
    ok(ask(seller))
    assert fake_ai.requests["assistant"][0].input.today.isoformat() == "2026-11-30"


def test_four_rounds_of_tools_and_then_a_round_that_must_answer(seller: Seller, fake_ai: FakeAiClient) -> None:
    mine = request_with(seller)
    script(
        fake_ai,
        *(tools_step(get_call(mine.request_id)) for _ in range(4)),
        answer_step("Xong.", cited=[mine.request_id]),
    )
    reply = ok(ask(seller))
    assert rounds_left_of(fake_ai) == [4, 3, 2, 1, 0]
    assert [len(request.input.steps) for request in fake_ai.requests["assistant"]] == [0, 1, 2, 3, 4]
    assert len(reply["steps"]) == 4 and reply["cited_request_ids"] == [mine.request_id]


def test_a_model_that_asks_for_tools_with_no_round_left_is_a_502_and_gives_the_place_back(
    seller: Seller, fake_ai: FakeAiClient
) -> None:
    script(fake_ai, *(tools_step(stats_call()) for _ in range(5)))
    response = ask(seller)
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"
    assert fake_ai.calls["assistant"] == 5  # 4 rounds of tools, then the one that had to answer
    assert counter("assistant", seller.shop_id, clock.epoch_s()) == 0


def test_three_tools_of_one_round_all_run_and_each_is_shown(seller: Seller, fake_ai: FakeAiClient) -> None:
    mine = request_with(seller)
    script(
        fake_ai,
        tools_step(list_call(), get_call(mine.request_id), stats_call(30)),
        answer_step("Xong.", cited=[mine.request_id]),
    )
    reply = ok(ask(seller))
    assert [step["tool"] for step in reply["steps"]] == ["list_requests", "get_request", "get_stats"]
    assert reply["steps"][0]["summary_vi"] == "Xem 1 yêu cầu"
    assert reply["steps"][1]["summary_vi"].startswith("Mở yêu cầu ") and reply["steps"][1]["request_id"]
    assert reply["steps"][2]["summary_vi"] == "Xem thống kê 30 ngày"
    assert len(fake_ai.requests["assistant"][1].input.steps) == 3


def test_the_default_fake_answers_tools_first_and_then_an_answer(seller: Seller, fake_ai: FakeAiClient) -> None:
    reply = ok(ask(seller))  # no script: `assistant_step.tools.json` then `assistant_step.answer.json`
    assert [step["tool"] for step in reply["steps"]] == ["list_requests", "get_stats"]
    assert reply["steps"][0]["summary_vi"] == "Xem 0 yêu cầu nhãn Nghi giả trong 7 ngày qua"
    assert reply["steps"][1]["summary_vi"] == "Xem thống kê 7 ngày"


# ------------------------------------------------------------------------------------ wrong arguments


def test_a_tool_with_wrong_arguments_answers_ok_false_and_the_model_can_try_again(
    seller: Seller, fake_ai: FakeAiClient
) -> None:
    mine = request_with(seller)
    script(
        fake_ai,
        tools_step(get_call(None)),
        tools_step(get_call(mine.request_id)),
        answer_step("Xong.", cited=[mine.request_id]),
    )
    reply = ok(ask(seller))  # not a 500
    failed = fake_ai.requests["assistant"][1].input.steps[0].result
    assert failed.ok is False and failed.error_code is AssistantToolErrorCode.bad_arguments and failed.data is None
    retried = fake_ai.requests["assistant"][2].input.steps[1].result
    assert retried.ok is True and isinstance(retried.data, AssistantGetRequestData) and retried.data.found
    assert reply["cited_request_ids"] == [mine.request_id]
    assert "tham số" in reply["steps"][0]["summary_vi"]


def test_days_out_of_range_and_a_malformed_id_are_wrong_arguments(seller: Seller) -> None:
    tools = Tools(seller.shop_id)
    for call in (
        AssistantToolCall.model_construct(
            tool=AssistantTool.get_stats, request_id=None, label=None, status=None, order_code=None, days=0
        ),
        AssistantToolCall.model_construct(
            tool=AssistantTool.list_requests, request_id=None, label=None, status=None, order_code=None, days=31
        ),
        AssistantToolCall.model_construct(
            tool=AssistantTool.get_request, request_id="not-an-id", label=None, status=None, order_code=None, days=None
        ),
    ):
        result = tools.run(call).result
        assert result.ok is False and result.error_code is AssistantToolErrorCode.bad_arguments


# --------------------------------------------------------------------------------------------- filters


def test_days_filters_by_created_at_and_list_is_newest_first_with_a_total(seller: Seller) -> None:
    old = request_with(seller, order_code="DH-OLD001")
    recent = [request_with(seller, order_code=f"DH-NEW{n:03d}") for n in range(23)]
    row = db.get_item("requests", {"shop_id": seller.shop_id, "request_id": old.request_id})
    assert row is not None
    row["created_at"] = clock.iso_utc(clock.now() - timedelta(days=10))
    db.table("requests").put_item(Item=row)
    tools = Tools(seller.shop_id)

    everything = tools.run(list_call()).result.data
    assert isinstance(everything, AssistantListData) and everything.total_matching == 24
    assert len(everything.requests) == 20  # at most 20, `total_matching` counted before the cut
    ids = [entry.request_id for entry in everything.requests]
    assert ids == sorted(ids, reverse=True)  # ULIDs: newest first

    week = tools.run(list_call(days=7)).result.data
    assert isinstance(week, AssistantListData) and week.total_matching == 23
    assert old.request_id not in {entry.request_id for entry in week.requests}
    assert {entry.request_id for entry in week.requests} <= {built.request_id for built in recent}

    stats = tools.run(stats_call()).result.data
    assert isinstance(stats, AssistantStatsData) and stats.total_requests == 23
    wide = tools.run(stats_call(30)).result.data
    assert isinstance(wide, AssistantStatsData) and wide.total_requests == 24


def test_list_filters_like_the_inbox(seller: Seller) -> None:
    fake = request_with(seller, label="suspected_fake", score=20, order_code="DH-FAKE01")
    request_with(seller, label="trusted", score=95, order_code="DH-GOOD01")
    only_c = request_with(seller, group="not_verifiable", order_code="DH-CCCC01")
    tools = Tools(seller.shop_id)
    by_label = tools.run(list_call(label="suspected_fake")).result.data
    assert isinstance(by_label, AssistantListData) and [row.request_id for row in by_label.requests] == [
        fake.request_id
    ]
    default = tools.run(list_call()).result.data
    assert isinstance(default, AssistantListData) and only_c.request_id not in {r.request_id for r in default.requests}
    by_code = tools.run(
        list_call(order_code="DH-CCCC01")
    ).result.data  # with a code, every request of the order is listed
    assert isinstance(by_code, AssistantListData) and [row.request_id for row in by_code.requests] == [
        only_c.request_id
    ]
    stats = tools.run(stats_call()).result.data  # a request of group (c) only is counted by the statistics
    assert isinstance(stats, AssistantStatsData) and stats.total_requests == 3
    assert stats.by_label.not_photo_verified == 1


# ---------------------------------------------------------------------------------------------- the clock


def test_a_tools_step_that_comes_back_after_18_seconds_is_not_run(
    seller: Seller, fake_ai: FakeAiClient, loop_clock: LoopClock
) -> None:
    mine = request_with(seller)

    def late(_: AiAssistantRequest) -> Any:
        loop_clock.t = 18.5
        return tools_step(get_call(mine.request_id))

    script(fake_ai, late, answer_step("Xong."))
    reply = ok(ask(seller))
    second = fake_ai.requests["assistant"][1].input
    assert second.rounds_left == 0 and second.steps == []  # asked at once to answer, with the steps there were
    assert reply["steps"] == [] and fake_ai.calls["assistant"] == 2


def test_a_tools_step_that_comes_back_before_18_seconds_is_run_and_the_next_round_after_it_is_not(
    seller: Seller, fake_ai: FakeAiClient, loop_clock: LoopClock
) -> None:
    mine = request_with(seller)

    def early(_: AiAssistantRequest) -> Any:
        loop_clock.t = 17.5
        return tools_step(get_call(mine.request_id))

    def late(_: AiAssistantRequest) -> Any:
        loop_clock.t = 18.5
        return tools_step(get_call(mine.request_id))

    script(fake_ai, early, late, answer_step("Xong.", cited=[mine.request_id]))
    reply = ok(ask(seller))
    assert rounds_left_of(fake_ai) == [4, 3, 0]  # the 2nd round was still allowed to ask; the 3rd must answer
    assert len(fake_ai.requests["assistant"][2].input.steps) == 1  # the tools of the 2nd round did not run
    assert len(reply["steps"]) == 1


def test_after_24_seconds_without_an_answer_the_fixed_sentence_comes_with_the_steps_done(
    seller: Seller, fake_ai: FakeAiClient, loop_clock: LoopClock
) -> None:
    mine = request_with(seller)

    def first(_: AiAssistantRequest) -> Any:
        loop_clock.t = 5.0
        return tools_step(get_call(mine.request_id))

    def slow(_: AiAssistantRequest) -> Any:
        loop_clock.t = 24.5
        return tools_step(stats_call())

    script(fake_ai, first, slow, answer_step("Không bao giờ tới."))
    response = ask(seller)
    reply = ok(response)
    assert reply["answer_vi"] == "Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn."
    assert reply["cited_request_ids"] == [] and reply["drafts"] == []
    assert [step["tool"] for step in reply["steps"]] == ["get_request"]
    assert fake_ai.calls["assistant"] == 2  # no call after the 24 seconds mark
    assert counter("assistant", seller.shop_id, clock.epoch_s()) == 1  # a fixed answer is still a question
    assert reply["messages_left_today"] == 29


def test_a_call_still_running_at_24_seconds_is_given_up_and_its_cost_is_not_counted(
    seller: Seller, fake_ai: FakeAiClient, loop_clock: LoopClock
) -> None:
    release = threading.Event()

    def first(_: AiAssistantRequest) -> Any:
        loop_clock.t = 23.95  # past 18 seconds: the tools are not run; 0.05 s are left until 24
        return tools_step(stats_call(), cost_micros=190)

    def hangs(_: AiAssistantRequest) -> Any:
        release.wait(10)
        return answer_step("Quá muộn.", cost_micros=777)

    script(fake_ai, first, hangs)
    try:
        reply = ok(ask(seller))
    finally:
        release.set()
    assert reply["answer_vi"] == "Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn."
    assert fake_ai.requests["assistant"][1].input.rounds_left == 0
    assert cost.today_micros() == 190  # the call that was given up is not counted


# ----------------------------------------------------------------------------------- the fixed answers


def test_the_function_that_says_it_cannot_is_a_502(seller: Seller, fake_ai: FakeAiClient) -> None:
    from app.ai_client import AiUnavailable

    script(fake_ai, AiUnavailable("down"))
    response = ask(seller)
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"
    assert counter("assistant", seller.shop_id, clock.epoch_s()) == 0


def test_get_request_gives_the_stored_label_score_signals_hard_rules_and_decision(seller: Seller) -> None:
    built = request_with(seller, label="suspected_fake", score=22)
    row = db.get_item("requests", {"shop_id": seller.shop_id, "request_id": built.request_id})
    assert row is not None
    row["items"][0]["verdict"]["hard_rules"] = [{"code": "virtual_camera", "message_vi": "Phát hiện camera ảo."}]
    row["items"][0]["decision"] = {
        "decision": "reject",
        "note": "Đã từ chối.",
        "decided_at": "2026-11-29T08:50:00.000Z",
    }
    db.table("requests").put_item(Item=row)
    data = Tools(seller.shop_id).run(get_call(built.request_id)).result.data
    assert isinstance(data, AssistantGetRequestData) and data.request is not None
    item = data.request.items[0]
    assert item.label is not None and item.label.value == "suspected_fake" and item.trust_score == 22
    assert [rule.value for rule in item.hard_rules] == ["virtual_camera"]
    assert len(item.signals) == 6 and item.suggested_action is not None
    assert item.decision is not None and item.decision.decision.value == "reject"
    assert (item.line_value_vnd, item.quantity, item.product_mismatch) == (100_000, 1, False)
