"""The cost of each request (A6b2): `requests.llm_cost_micros` and `llm_calls` add up every call of the AI function.

The counter of the day (`cost#<day>`) is unchanged by it. Everything runs on moto with the fake AI client, through the
real buyer flow and the real pipeline handler.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from app import cost, db, pipeline
from app.ai_client import ASSESS, CHECK_BEAT, CLASSIFY, FakeAiClient
from app.schemas.generated import AiErrorResponse, BeatCheckOutcome, ComplaintGroup, LlmUsage
from tests.capture.helpers import Started, make_shop, many_lines, play, play_all, request_row, start, submit
from tests.contract_schema import EXAMPLES

pytestmark = pytest.mark.usefixtures("_moto")


def error_answer(micros: int) -> AiErrorResponse:
    body = json.loads((EXAMPLES / "valid" / "ai_error_response.timeout.json").read_text(encoding="utf-8"))
    body["error"]["llm_usage"][0]["cost_usd_micros"] = micros
    return AiErrorResponse.model_validate(body)


def counter() -> dict[str, Any]:
    return db.get_item("counters", {"counter_key": cost.counter_key()}) or {}


def run_pipeline(started: Started) -> str:
    event = {"shop_id": started.shop.shop_id, "request_id": started.request_id}
    return pipeline.handler(event, None)["result"]


def spent(started: Started) -> tuple[int, int]:
    row = request_row(started)
    return int(row["llm_cost_micros"]), int(row["llm_calls"])


def test_a_one_line_request_adds_up_classify_the_beat_checks_and_the_assessment(fake_ai: FakeAiClient) -> None:
    started = start(make_shop(["Cốc gốm men lam"]))
    assert spent(started) == (fake_ai.cost_micros[CLASSIFY], 1)  # the row is born with the cost of classify
    play_all(started)
    assert run_pipeline(started) == "ready"

    costs = fake_ai.cost_micros
    assert spent(started) == (costs[CLASSIFY] + 3 * costs[CHECK_BEAT] + costs[ASSESS], 1 + 3 + 1)
    assert fake_ai.calls[CHECK_BEAT] == 3 and fake_ai.calls[ASSESS] == 1


def test_the_daily_counter_is_the_same_as_before(fake_ai: FakeAiClient) -> None:
    started = start(make_shop(["Cốc gốm men lam"]))
    play_all(started)
    run_pipeline(started)
    total, calls = spent(started)
    assert (counter()["cost_usd_micros"], counter()["llm_calls"]) == (total, calls)  # one request alone that day


def test_every_line_of_a_request_is_assessed_into_the_one_total(fake_ai: FakeAiClient) -> None:
    started = start(make_shop(many_lines(3)))
    play_all(started)
    run_pipeline(started)
    costs = fake_ai.cost_micros
    beats = fake_ai.calls[CHECK_BEAT]  # B = ceil(3/4) + 3 + 1 = 5
    assert beats == 5
    assert spent(started) == (costs[CLASSIFY] + beats * costs[CHECK_BEAT] + 3 * costs[ASSESS], 1 + beats + 3)


def test_a_retaken_beat_costs_both_checks(fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes.append(BeatCheckOutcome.fail)
    started = start(make_shop(["Cốc gốm men lam"]))
    play_all(started)
    assert fake_ai.calls[CHECK_BEAT] == 4
    assert spent(started) == (fake_ai.cost_micros[CLASSIFY] + 4 * fake_ai.cost_micros[CHECK_BEAT], 1 + 4)


def test_a_failed_beat_check_that_returned_usage_is_counted(fake_ai: FakeAiClient) -> None:
    failure = error_answer(777)
    fake_ai.fail_next(CHECK_BEAT, failure)
    started = start(make_shop(["Cốc gốm men lam"]))
    play(started)  # the check fails: the attempt is not counted, but the model was called
    wasted = failure.error.llm_usage
    assert spent(started) == (
        fake_ai.cost_micros[CLASSIFY] + sum(entry.cost_usd_micros for entry in wasted),
        1 + len(wasted),
    )
    assert counter()["cost_usd_micros"] == spent(started)[0]


def test_a_failed_assessment_that_returned_usage_is_counted(fake_ai: FakeAiClient) -> None:
    failure = error_answer(555)
    fake_ai.fail_next(ASSESS, failure)
    started = start(make_shop(["Cốc gốm men lam"]))
    play_all(started)
    before = spent(started)
    assert run_pipeline(started) == "needs_human"
    wasted = failure.error.llm_usage
    assert spent(started) == (
        before[0] + sum(entry.cost_usd_micros for entry in wasted),
        before[1] + len(wasted),
    )


def test_a_failure_to_write_the_cost_of_the_request_does_not_break_the_flow(
    fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    started = start(make_shop(["Cốc gốm men lam"]))
    born = spent(started)

    class Broken:
        """`app.db` as `app.cost` sees it, except that the `requests` table cannot be written."""

        def __getattr__(self, name: str) -> Any:
            return getattr(db, name)

        @staticmethod
        def table(name: str) -> Any:
            if name == "requests":
                raise RuntimeError("the table is down")
            return db.table(name)  # type: ignore[arg-type]

    monkeypatch.setattr(cost, "db", Broken())
    with caplog.at_level(logging.ERROR, logger="app.cost"):
        results = play_all(started)
        assert results[-1]["next"] == "done"  # the buyer is not told about it
        assert run_pipeline(started) == "ready"  # nor is the pipeline
    monkeypatch.setattr(cost, "db", db)

    assert spent(started) == born  # none of the later calls reached the request
    messages = [record.getMessage() for record in caplog.records]
    assert any(message.startswith("cost_per_request_failed request_id=") for message in messages)
    assert all("Cốc" not in message and "@" not in message for message in messages)
    # the counter of the day still has every call
    assert counter()["llm_calls"] == 1 + fake_ai.calls[CHECK_BEAT] + fake_ai.calls[ASSESS]


def test_a_request_that_does_not_exist_is_not_created_by_its_cost(fake_ai: FakeAiClient) -> None:
    usage = [LlmUsage.model_validate(entry) for entry in fake_ai._usage(CHECK_BEAT)]
    cost.add_usage(usage, shop_id="k7m4q2xa", request_id="01KB2Y3J6Q8W4N5T7V9XAC0DEF")
    assert db.table("requests").scan()["Items"] == []
    assert counter()["llm_calls"] == 1  # the counter of the day got it all the same


def test_a_request_that_needs_no_camera_is_born_with_the_cost_of_classify(fake_ai: FakeAiClient) -> None:
    fake_ai.groups["i1"] = ComplaintGroup.not_verifiable
    shop = make_shop(["Cốc gốm men lam"])
    assert submit(shop)["statusCode"] == 201
    row = db.query_by_shop("requests", shop.shop_id)[0]
    assert row["status"] == "ready"
    assert (row["llm_cost_micros"], row["llm_calls"]) == (fake_ai.cost_micros[CLASSIFY], 1)
