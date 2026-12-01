"""Limits, cost, errors, validation and log of endpoint 32 (B6a3)."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import clock, cost, db
from app.ai_client import AiUnavailable, FakeAiClient
from app.assistant import COST_CAP_VI
from app.main import handler
from tests.assistant.conftest import (
    ENDPOINT,
    answer_step,
    ask,
    counter,
    error_response,
    get_call,
    list_call,
    ok,
    request_with,
    script,
    stats_call,
    tools_step,
)
from tests.events import api_event, error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import Seller, call

SECONDS_TO_MIDNIGHT = 16 * 60 * 60  # the fake clock starts at 08:00 UTC


def used(seller: Seller) -> int:
    return counter("assistant", seller.shop_id, clock.epoch_s())


# ------------------------------------------------------------------------------------- the daily limit


def test_the_31st_question_of_the_day_is_a_429_with_retry_after_and_calls_no_model(
    seller: Seller, fake_ai: FakeAiClient, fake_clock: FakeClock
) -> None:
    script(fake_ai, *(answer_step() for _ in range(31)))
    left = [ok(ask(seller))["messages_left_today"] for _ in range(30)]
    assert left == list(range(29, -1, -1))
    blocked = ask(seller)
    assert blocked["statusCode"] == 429 and error_code(blocked) == "rate_limited"
    error = json_body(blocked)["error"]
    assert error["details"]["retry_after_s"] == SECONDS_TO_MIDNIGHT
    assert error["message_vi"] == "Hôm nay bạn đã hỏi đủ 30 câu."
    assert fake_ai.calls["assistant"] == 30
    fake_clock.advance(SECONDS_TO_MIDNIGHT)  # 00:00 UTC: a new day, a new count
    assert ok(ask(seller))["messages_left_today"] == 29


def test_the_limit_is_per_shop_and_follows_the_variable(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, other_seller: Seller, fake_ai: FakeAiClient
) -> None:
    monkeypatch.setenv("RATE_ASSISTANT_PER_SHOP_DAY", "2")
    script(fake_ai, *(answer_step() for _ in range(5)))
    ok(ask(seller))
    ok(ask(seller))
    blocked = ask(seller)
    assert blocked["statusCode"] == 429
    assert json_body(blocked)["error"]["message_vi"] == "Hôm nay bạn đã hỏi đủ 2 câu."
    assert ok(ask(other_seller))["messages_left_today"] == 1  # the other shop has its own count


def test_31_questions_at_once_let_30_through(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, fake_ai: FakeAiClient
) -> None:
    script(fake_ai, *(answer_step() for _ in range(31)))
    lock = threading.Lock()
    real_client = db.dynamodb_client()

    class AtomicClient:
        """moto does not apply a conditional write to one item atomically when threads write at once (real DynamoDB
        does). The lock gives moto the atomicity of the real service, as in the C4 rate limit test (Q01)."""

        def __getattr__(self, name: str) -> Any:
            return getattr(real_client, name)

        def update_item(self, **kwargs: Any) -> Any:
            with lock:
                return real_client.update_item(**kwargs)

    monkeypatch.setattr(db, "dynamodb_client", lambda: AtomicClient())
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = [response["statusCode"] for response in pool.map(lambda _: ask(seller), range(31))]
    assert codes.count(200) == 30 and codes.count(429) == 1
    assert used(seller) == 30


# ------------------------------------------------------------------------------------------- failures


def test_502_gives_the_place_back_when_the_function_cannot_be_called(seller: Seller, fake_ai: FakeAiClient) -> None:
    script(fake_ai, AiUnavailable("The AI function could not be invoked"))
    response = ask(seller)
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"
    assert used(seller) == 0


def test_502_for_an_error_answer_counts_its_cost_and_gives_the_place_back(
    seller: Seller, fake_ai: FakeAiClient
) -> None:
    script(fake_ai, error_response("llm_bad_output", cost_micros=90))
    response = ask(seller)
    assert response["statusCode"] == 502 and error_code(response) == "ai_unavailable"
    assert used(seller) == 0
    assert cost.today_micros() == 90  # a failed call still cost money


def test_502_in_a_later_round_keeps_the_cost_of_the_rounds_before(seller: Seller, fake_ai: FakeAiClient) -> None:
    script(fake_ai, tools_step(list_call(), cost_micros=200), AiUnavailable("down"))
    assert ask(seller)["statusCode"] == 502
    assert used(seller) == 0 and cost.today_micros() == 200


def test_503_when_the_hard_cap_is_reached_before_the_first_round(seller: Seller, fake_ai: FakeAiClient) -> None:
    db.table("counters").put_item(Item={"counter_key": cost.counter_key(), "cost_usd_micros": 1_200_000})
    response = ask(seller)
    assert response["statusCode"] == 503 and error_code(response) == "daily_cap_reached"
    assert fake_ai.calls["assistant"] == 0 and used(seller) == 0


def test_the_hard_cap_reached_in_the_middle_gives_the_fixed_sentence_with_the_steps_done(
    monkeypatch: pytest.MonkeyPatch, seller: Seller, fake_ai: FakeAiClient
) -> None:
    monkeypatch.setenv("DAILY_COST_HARD_USD", "0.0005")  # 500 micro-USD
    script(fake_ai, tools_step(list_call(), cost_micros=600), answer_step("Không tới."))
    reply = ok(ask(seller))
    assert reply["answer_vi"] == COST_CAP_VI == "Hệ thống đã chạm giới hạn chi phí hôm nay, bạn thử lại ngày mai."
    assert [step["tool"] for step in reply["steps"]] == ["list_requests"]
    assert reply["cited_request_ids"] == [] and reply["drafts"] == []
    assert fake_ai.calls["assistant"] == 1 and used(seller) == 1  # a fixed sentence still counts as a question


# ------------------------------------------------------------------------------------------------ cost


def test_every_round_adds_its_usage_to_the_daily_counter(seller: Seller, fake_ai: FakeAiClient) -> None:
    mine = request_with(seller)
    script(
        fake_ai,
        tools_step(get_call(mine.request_id), cost_micros=190),
        tools_step(stats_call(), cost_micros=300),
        answer_step("Xong.", cited=[mine.request_id], cost_micros=410),
    )
    ok(ask(seller))
    item = db.get_item("counters", {"counter_key": cost.counter_key()})
    assert item is not None
    assert item["cost_usd_micros"] == 190 + 300 + 410 and item["llm_calls"] == 3


def test_the_correction_round_is_paid_like_the_others(seller: Seller, fake_ai: FakeAiClient) -> None:
    script(
        fake_ai,
        answer_step("A", cited=["01KB9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z9Z"], cost_micros=100),
        answer_step("B", cost_micros=50),
    )
    ok(ask(seller))
    assert cost.today_micros() == 150


# -------------------------------------------------------------------------------------- the request


def test_401_without_a_cookie_or_with_a_bad_one(seller: Seller, fake_ai: FakeAiClient) -> None:
    assert ask(None)["statusCode"] == 401
    assert ask(Seller("x", "0", "p", "not.a.cookie"))["statusCode"] == 401
    assert fake_ai.calls["assistant"] == 0


def test_only_post_is_routed(seller: Seller) -> None:
    assert call("GET", ENDPOINT, cookie=seller.cookie)["statusCode"] == 404


@pytest.mark.parametrize(
    "body",
    [
        {"message": "", "history": []},
        {"message": "   \n ", "history": []},
        {"message": "x" * 501, "history": []},
        {"history": []},
        {"message": "Chào"},
        {"message": "Chào", "history": [{"role": "user", "text": "a"}] * 11},
        {"message": "Chào", "history": [{"role": "user", "text": "x" * 2101}]},
        {"message": "Chào", "history": [{"role": "system", "text": "a"}]},
        {"message": "Chào", "history": [{"role": "user", "text": ""}]},
        {"message": "Chào", "history": [], "shop_id": "abcd1234"},
    ],
)
def test_a_bad_body_is_a_400_before_any_place_is_taken(seller: Seller, fake_ai: FakeAiClient, body: Any) -> None:
    response = call("POST", ENDPOINT, body=body, cookie=seller.cookie)
    assert response["statusCode"] == 400 and error_code(response) == "validation_failed"
    assert used(seller) == 0 and fake_ai.calls["assistant"] == 0


def test_the_edges_of_the_body_are_valid(seller: Seller, fake_ai: FakeAiClient) -> None:
    script(fake_ai, answer_step())
    history = [{"role": "user" if n % 2 == 0 else "assistant", "text": "x" * 2100} for n in range(10)]
    ok(ask(seller, "x" * 500, history))
    assert len(fake_ai.requests["assistant"][0].input.history) == 10


def test_a_body_that_is_not_json_is_a_400(seller: Seller) -> None:
    event = api_event("POST", ENDPOINT, body="not json", cookies=[f"tk_seller={seller.cookie}"])
    event["headers"]["content-type"] = "application/json"
    assert handler(event, None)["statusCode"] == 400


# ----------------------------------------------------------------------------------------------- the log


def test_the_log_has_counts_and_names_but_no_question_answer_complaint_or_result(
    caplog: pytest.LogCaptureFixture, seller: Seller, fake_ai: FakeAiClient
) -> None:
    complaint = "Khiếu nại rất riêng ZEBRA-QUOKKA về chiếc cốc"
    built = request_with(seller, complaint=complaint)
    script(
        fake_ai,
        tools_step(get_call(built.request_id), list_call()),
        answer_step("Câu trả lời riêng PLATYPUS-KIWI.", cited=[built.request_id]),
    )
    caplog.set_level(logging.DEBUG, logger="app")
    ok(ask(seller, "Câu hỏi riêng WOMBAT-LLAMA?", history=[{"role": "user", "text": "Lịch sử riêng OKAPI-YAK"}]))
    records = [record for record in caplog.records if record.name.startswith("app")]  # not the SDK, moto or boto
    text = "\n".join(record.getMessage() for record in records)
    for secret in ("ZEBRA-QUOKKA", "PLATYPUS-KIWI", "WOMBAT-LLAMA", "OKAPI-YAK", complaint, "Hồ sơ nào"):
        assert secret not in text, secret
    line = next(record.getMessage() for record in records if "assistant_question" in record.getMessage())
    assert "ai_calls=2" in line and "tools=get_request,list_requests" in line and "outcome=answer" in line
    assert "input_tokens=" in line and "output_tokens=" in line
