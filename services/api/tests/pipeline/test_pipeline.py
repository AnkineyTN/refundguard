"""`PipelineFunction` (C3b): the `assess` input of every unit, the writes, the failure paths and the guards.

Everything runs on moto with `AI_RUNTIME=fake`; the requests are made through the real buyer flow (C2c), so the rows
the pipeline reads are the ones C2c writes.
"""

from __future__ import annotations

import copy
import json
import threading
import time
from collections import deque
from typing import Any

import pytest

from app import ai_client, cost, db, inbox, pipeline
from app.ai_client import ASSESS, AiUnavailable, FakeAiClient
from app.config import Settings, get_settings
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiErrorResponse,
    BeatCheckOutcome,
    ComplaintGroup,
    LlmTier,
    VerdictLabel,
)
from tests.capture.helpers import Started, many_lines, session_row
from tests.contract_schema import EXAMPLES, assert_matches_schema
from tests.pipeline.helpers import (
    CHEAP_SOFT_CAP,
    pipeline_event,
    played,
    request_row,
    requests_by_item,
    set_status,
    steer,
)

pytestmark = pytest.mark.usefixtures("_moto")


def run(started: Started) -> str:
    return pipeline.handler(pipeline_event(started), None)["result"]


def counter() -> dict[str, Any]:
    item = db.get_item("counters", {"counter_key": cost.counter_key()})
    return item or {}


def error_answer(micros: int) -> AiErrorResponse:
    body = json.loads((EXAMPLES / "valid" / "ai_error_response.timeout.json").read_text(encoding="utf-8"))
    body["error"]["llm_usage"][0]["cost_usd_micros"] = micros
    return AiErrorResponse.model_validate(body)


# ------------------------------------------------------------------------------------- the input


@pytest.mark.parametrize("count", [1, 3, 10])
def test_one_assess_call_per_unit_with_the_beats_of_that_unit(
    count: int, fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    started = played(many_lines(count))
    assert trigger.invocations == [pipeline_event(started)]

    assert run(started) == "ready"

    assert fake_ai.calls[ASSESS] == count
    session = session_row(started)
    planned = session["challenge"]["beats"]
    rotate_unit = next(beat["item_ids"][0] for beat in planned if beat["role"] == "rotate")
    sent = requests_by_item(fake_ai)
    assert sorted(sent) == sorted(f"i{number}" for number in range(1, count + 1))
    for item_id, request in sent.items():
        assert_matches_schema("ai_assess_request", to_contract_json(request))
        beats = request.input.beats
        expected = ["overview", "closeup", *(["rotate"] if item_id == rotate_unit else [])]
        assert [beat.role.value for beat in beats] == expected
        assert item_id in planned[beats[0].index - 1]["item_ids"]
        assert planned[beats[1].index - 1]["item_ids"] == [item_id]
        for beat in beats:
            for attempt in beat.attempts:
                prefix = f"frames/{started.shop.shop_id}/{started.request_id}/b{beat.index}-a{attempt.attempt}-"
                assert attempt.frame_keys and all(key.startswith(prefix) for key in attempt.frame_keys)
        assert request.input.tier is LlmTier.strong
        assert request.input.sibling_closeup_keys == []
        assert request.input.request_id == started.request_id
        assert 1 <= len(request.input.reference_image_keys) <= 3


def test_the_input_holds_the_unit_and_the_complaint_of_that_unit(fake_ai: FakeAiClient) -> None:
    started = played(many_lines(2))
    assert run(started) == "ready"
    row = request_row(started)
    for item in row["items"]:
        sent = requests_by_item(fake_ai)[item["item_id"]].input
        assert sent.complaint_text == item["complaint_text"]
        assert sent.product_name == item["product_name"]
        assert sent.order_code == row["order_code"]
        assert sent.group is ComplaintGroup.physical_damage
        assert sent.damage_location_vi == item["classification"]["damage_location_vi"]


def test_both_attempts_of_a_retaken_beat_are_sent(fake_ai: FakeAiClient) -> None:
    fake_ai.beat_outcomes = deque([BeatCheckOutcome.fail])  # the first try of beat 1 fails, the retake passes
    started = played(many_lines(1))
    assert run(started) == "ready"
    overview = requests_by_item(fake_ai)["i1"].input.beats[0]
    assert [(a.attempt, a.outcome.value) for a in overview.attempts] == [(1, "fail"), (2, "pass")]
    assert overview.attempts[0].check is not None and overview.attempts[0].capture_meta is not None


def test_no_unit_has_a_sibling_closeup_when_every_line_is_another_product(fake_ai: FakeAiClient) -> None:
    """An order has no two lines of one product, so the sibling list is always empty."""
    started = played(["Coc su", "Dia su", "Binh hoa", "Chen su"])
    assert run(started) == "ready"
    sent = requests_by_item(fake_ai)
    assert sorted(sent) == ["i1", "i2", "i3", "i4"]
    for request in sent.values():
        assert request.input.sibling_closeup_keys == []


def test_a_line_that_is_not_photographed_adds_no_sibling(fake_ai: FakeAiClient) -> None:
    fake_ai.groups["i2"] = ComplaintGroup.not_verifiable
    started = played(["Coc su", "Dia su"])
    assert run(started) == "ready"
    assert fake_ai.calls[ASSESS] == 1
    assert requests_by_item(fake_ai)["i1"].input.sibling_closeup_keys == []


# ---------------------------------------------------------------------------- label, score, writes


def test_the_request_gets_the_worst_label_and_the_lowest_score(fake_ai: FakeAiClient, monkeypatch: Any) -> None:
    steer(
        fake_ai,
        monkeypatch,
        labels={
            "i1": (VerdictLabel.trusted, 95),
            "i2": (VerdictLabel.need_more_evidence, 62),
            "i3": (VerdictLabel.trusted, 88),
        },
    )
    started = played(many_lines(3))
    assert run(started) == "ready"
    row = request_row(started)
    assert row["status"] == "ready"
    assert (row["label"], row["trust_score"]) == ("need_more_evidence", 62)
    assert row["assessed_at"] is not None
    assert [(i["label"], i["trust_score"]) for i in row["items"]] == [
        ("trusted", 95),
        ("need_more_evidence", 62),
        ("trusted", 88),
    ]
    assert all(item["verdict"]["item_id"] == item["item_id"] for item in row["items"])


def test_a_group_c_item_keeps_its_label_and_has_no_score(fake_ai: FakeAiClient, monkeypatch: Any) -> None:
    steer(fake_ai, monkeypatch, labels={"i1": (VerdictLabel.trusted, 91)})
    fake_ai.groups["i2"] = ComplaintGroup.not_verifiable
    started = played(many_lines(2))
    assert run(started) == "ready"
    row = request_row(started)
    assert fake_ai.calls[ASSESS] == 1
    assert row["items"][1]["verdict"] is None and row["items"][1]["label"] == "not_photo_verified"
    assert (row["label"], row["trust_score"]) == ("not_photo_verified", 91)  # (c) ranks below trusted, above the rest


def test_a_suspected_fake_unit_makes_the_request_suspected_fake(fake_ai: FakeAiClient, monkeypatch: Any) -> None:
    steer(fake_ai, monkeypatch, labels={"i2": (VerdictLabel.suspected_fake, 31)})
    started = played(many_lines(2))
    assert run(started) == "ready"
    row = request_row(started)
    assert (row["label"], row["trust_score"]) == ("suspected_fake", 31)
    assert all(item["decision"] is None for item in row["items"])  # the seller decides, never the pipeline


def test_the_pipeline_writes_only_its_fields(fake_ai: FakeAiClient) -> None:
    started = played(many_lines(2))
    before = request_row(started)
    assert run(started) == "ready"
    after = request_row(started)
    assert after["capture"] == before["capture"]
    for old, new in zip(before["items"], after["items"], strict=True):
        assert {k: v for k, v in new.items() if k not in ("verdict", "label", "trust_score")} == {
            k: v for k, v in old.items() if k not in ("verdict", "label", "trust_score")
        }
    for key in ("buyer_name", "buyer_email", "order_code", "created_at", "assess_tier", "classification_source"):
        assert after[key] == before[key]


def test_the_cost_of_every_call_is_counted(fake_ai: FakeAiClient) -> None:
    started = played(many_lines(3))
    before = counter()
    assert run(started) == "ready"
    after = counter()
    assert after["cost_usd_micros"] - before["cost_usd_micros"] == 3 * fake_ai.cost_micros[ASSESS]
    assert after["llm_calls"] - before["llm_calls"] == 3


def test_the_audit_log_says_the_assessment_is_ready() -> None:
    started = played(many_lines(2))
    assert run(started) == "ready"
    actions = [entry.action.value for entry in inbox._log_entries(started.request_id)]
    assert actions[-1] == "assessment_ready"
    assert "assessment_failed" not in actions


# ------------------------------------------------------------------------------------- concurrency


@pytest.mark.parametrize(("setting", "expected"), [(None, 3), ("1", 1), ("2", 2)])
def test_never_more_than_assess_concurrency_calls_at_once(
    setting: str | None, expected: int, fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    if setting is not None:
        monkeypatch.setenv("ASSESS_CONCURRENCY", setting)
    probe = steer(fake_ai, monkeypatch, delay_s=0.05)
    started = played(many_lines(6))
    assert run(started) == "ready"
    assert fake_ai.calls[ASSESS] == 6
    assert probe.peak == expected  # the limit is reached (6 units, 50 ms each) and never passed


# -------------------------------------------------------------------------------------- failures


def test_a_unit_whose_call_fails_has_no_verdict_and_the_request_needs_a_person(
    fake_ai: FakeAiClient, monkeypatch: Any
) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")  # the calls go in the order of the units: i1 is the first
    fake_ai.fail_next(ASSESS, AiUnavailable("the AI function failed"))
    started = played(many_lines(3))
    before = counter()
    assert run(started) == "needs_human"
    row = request_row(started)
    assert row["status"] == "needs_human"
    assert row["items"][0]["verdict"] is None and row["items"][0]["label"] is None
    assert all(item["verdict"] is not None and item["label"] == "trusted" for item in row["items"][1:])
    assert row["label"] is None  # a failed run sets no request label
    assert counter()["cost_usd_micros"] - before["cost_usd_micros"] == 2 * fake_ai.cost_micros[ASSESS]
    actions = [entry.action.value for entry in inbox._log_entries(started.request_id)]
    assert actions[-1] == "assessment_failed"


def test_the_cost_of_a_failed_call_is_still_counted(fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    fake_ai.fail_next(ASSESS, error_answer(777))
    started = played(many_lines(2))
    before = counter()
    assert run(started) == "needs_human"
    row = request_row(started)
    assert row["status"] == "needs_human"
    assert row["items"][0]["verdict"] is None and row["items"][1]["verdict"] is not None
    after = counter()
    assert after["cost_usd_micros"] - before["cost_usd_micros"] == 777 + fake_ai.cost_micros[ASSESS]
    assert after["llm_calls"] - before["llm_calls"] == 3 + 1  # three attempts of the failed call, one good call


def test_a_failed_unit_leaves_the_request_without_a_label(
    fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    fake_ai.fail_next(ASSESS, AiUnavailable("down"))
    started = played(many_lines(2))
    assert run(started) == "needs_human"
    label, score = inbox.request_label_and_score(request_row(started)["items"])
    assert (label, score) == (None, None)  # the inbox sorts a needs_human request by its status, not by a label


def test_a_call_that_runs_out_of_time_is_a_failed_unit(fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()

    def hold_the_second_unit(request: Any) -> None:
        if request.input.item_id == "i2":
            release.wait(10)

    steer(fake_ai, monkeypatch, before=hold_the_second_unit)
    monkeypatch.setattr(pipeline, "_budget_s", lambda _context: 0.5)
    started = played(many_lines(3))
    try:
        assert run(started) == "needs_human"
    finally:
        release.set()
    row = request_row(started)
    assert row["status"] == "needs_human"
    assert [item["verdict"] is not None for item in row["items"]] == [True, False, True]


def test_a_verdict_for_another_unit_is_not_stored(fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> None:
    original = fake_ai.assess

    def wrong_unit(request: Any) -> Any:
        answer = original(request)
        return answer.model_copy(update={"item_id": "i9"}) if request.input.item_id == "i1" else answer

    monkeypatch.setattr(fake_ai, "assess", wrong_unit)
    started = played(many_lines(2))
    assert run(started) == "needs_human"
    row = request_row(started)
    assert row["items"][0]["verdict"] is None and row["items"][1]["verdict"] is not None


def test_an_unexpected_error_does_not_leave_the_request_assessing(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(pipeline, "build_request", boom)
    started = played(many_lines(2))
    assert run(started) == "needs_human"  # the handler does not raise
    assert request_row(started)["status"] == "needs_human"
    actions = [entry.action.value for entry in inbox._log_entries(started.request_id)]
    assert actions[-1] == "assessment_failed"


def test_a_request_without_a_session_goes_to_the_seller(fake_ai: FakeAiClient) -> None:
    started = played(many_lines(1))
    db.table("capture_sessions").delete_item(Key={"request_id": started.request_id})
    assert run(started) == "needs_human"
    assert fake_ai.calls[ASSESS] == 0
    assert request_row(started)["status"] == "needs_human"


@pytest.mark.parametrize(
    "event",
    [{}, {"shop_id": "x"}, {"shop_id": "k7m4q2xa", "request_id": "nope"}, None, "text"],
)
def test_a_malformed_event_does_nothing(event: Any, fake_ai: FakeAiClient) -> None:
    assert pipeline.handler(event, None) == {"result": "skipped"}
    assert fake_ai.total_calls == 0


def test_an_unknown_request_does_nothing(fake_ai: FakeAiClient) -> None:
    started = played(many_lines(1))
    event = {"shop_id": started.shop.shop_id, "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF"}
    assert pipeline.handler(event, None) == {"result": "skipped"}
    assert fake_ai.calls[ASSESS] == 0


# ------------------------------------------------------------------------------------ the tier


def test_a_strong_request_is_assessed_strong_while_the_cap_allows_it(fake_ai: FakeAiClient) -> None:
    started = played(many_lines(2))
    assert request_row(started)["assess_tier"] == "strong"
    assert run(started) == "ready"
    assert {r.input.tier for r in fake_ai.requests[ASSESS]} == {LlmTier.strong}


def test_over_the_soft_cap_every_call_uses_fast(fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> None:
    started = played(many_lines(3))
    assert request_row(started)["assess_tier"] == "strong"  # chosen when the request was sent
    monkeypatch.setenv("DAILY_COST_SOFT_USD", CHEAP_SOFT_CAP)  # the day's cost is over the cap by now
    assert run(started) == "ready"
    assert fake_ai.calls[ASSESS] == 3
    assert {r.input.tier for r in fake_ai.requests[ASSESS]} == {LlmTier.fast}
    assert {item["verdict"]["model_tier"] for item in request_row(started)["items"]} == {"fast"}


def test_a_fast_request_is_never_raised_to_strong(fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAILY_COST_SOFT_USD", CHEAP_SOFT_CAP)
    started = played(many_lines(1))
    assert request_row(started)["assess_tier"] == "fast"
    monkeypatch.setenv("DAILY_COST_SOFT_USD", "50")
    assert run(started) == "ready"
    assert {r.input.tier for r in fake_ai.requests[ASSESS]} == {LlmTier.fast}


# ------------------------------------------------------------------------------------ repeat calls


@pytest.mark.parametrize("status", ["ready", "needs_human", "reopened"])
def test_a_second_call_for_a_finished_request_calls_nothing(status: str, fake_ai: FakeAiClient) -> None:
    started = played(many_lines(2))
    assert run(started) == "ready"
    calls, row = fake_ai.calls[ASSESS], request_row(started)
    spent = counter()["cost_usd_micros"]
    if status != "ready":
        set_status(started, status)
        row = request_row(started)
    assert run(started) == "skipped"
    assert fake_ai.calls[ASSESS] == calls
    assert request_row(started) == row
    assert counter()["cost_usd_micros"] == spent


def test_a_request_the_seller_reopened_while_assessing_is_not_overwritten(
    fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    started = played(many_lines(3))
    opened = threading.Event()

    def reopen_during_the_first_call(_: Any) -> None:
        if not opened.is_set():
            opened.set()
            inbox.reopen(started.shop.shop_id, started.request_id)

    steer(fake_ai, monkeypatch, before=reopen_during_the_first_call)
    before = counter()
    assert run(started) == "stopped"
    row = request_row(started)
    assert row["status"] == "reopened"
    assert all(item["verdict"] is None and item["label"] is None for item in row["items"])
    assert row["assessed_at"] is None and row["label"] is None
    assert fake_ai.calls[ASSESS] == 1  # the next unit is only submitted after the result of the first is handled
    assert counter()["llm_calls"] - before["llm_calls"] == 1  # what ran is still paid for and counted
    actions = [entry.action.value for entry in inbox._log_entries(started.request_id)]
    assert "assessment_ready" not in actions and "assessment_failed" not in actions


def test_no_second_call_starts_before_the_first_result_is_handled(
    fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    started = played(many_lines(3))
    first_done = threading.Event()
    release_main = threading.Event()
    original_write = pipeline._write_verdict

    def slow_write(*args: Any, **kwargs: Any) -> bool | None:
        first_done.set()  # the first call has returned; the main thread is about to write its verdict
        release_main.wait(10)
        return original_write(*args, **kwargs)

    monkeypatch.setattr(pipeline, "_write_verdict", slow_write)
    probe = steer(fake_ai, monkeypatch)
    outcome: list[str] = []
    runner = threading.Thread(target=lambda: outcome.append(run(started)))
    runner.start()
    try:
        assert first_done.wait(10)
        time.sleep(0.3)  # long enough for a background thread to take a second unit, were one queued
        assert probe.order == ["i1"]
        assert fake_ai.calls[ASSESS] == 1
    finally:
        release_main.set()
        runner.join(30)
    assert outcome == ["ready"]
    assert probe.order == ["i1", "i2", "i3"]
    assert probe.peak == 1


def test_units_never_submitted_before_the_deadline_are_counted_as_timed_out(
    fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    release = threading.Event()

    def hold_the_first_unit(request: Any) -> None:
        if request.input.item_id == "i1":
            release.wait(10)

    probe = steer(fake_ai, monkeypatch, before=hold_the_first_unit)
    monkeypatch.setattr(pipeline, "_budget_s", lambda _context: 0.5)
    started = played(many_lines(3))
    try:
        with caplog.at_level("ERROR", logger=pipeline.logger.name):
            assert run(started) == "needs_human"
    finally:
        release.set()
    assert probe.order == ["i1"]  # i2 and i3 were never submitted
    assert f"assess_timed_out request_id={started.request_id} units=3" in caplog.text
    row = request_row(started)
    assert row["status"] == "needs_human"
    assert all(item["verdict"] is None for item in row["items"])


def test_the_status_check_is_in_every_write(fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """A request that is no longer `assessing` when the verdicts come back keeps its status and its items."""
    started = played(many_lines(2))
    row_before = copy.deepcopy(request_row(started))

    def finish_elsewhere(_: Any) -> None:
        set_status(started, "needs_human")

    steer(fake_ai, monkeypatch, before=finish_elsewhere)
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    assert run(started) == "stopped"
    row = request_row(started)
    assert row["status"] == "needs_human"
    assert [item["verdict"] for item in row["items"]] == [item["verdict"] for item in row_before["items"]]


def test_the_pipeline_waits_longer_for_assess_than_the_api_does(
    fake_ai: FakeAiClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The API keeps 25 s for API Gateway; a strong `assess` may take 45 s per try (llm.md section 3)."""
    monkeypatch.setenv("AI_RUNTIME", "lambda")
    monkeypatch.setenv("AI_FUNCTION_NAME", "tk-test-ai")
    api_client: Any = ai_client.get_ai_client(get_settings())
    seen: list[Any] = []

    def get_client(settings: Settings) -> FakeAiClient:
        seen.append(ai_client.get_ai_client(settings))
        return fake_ai

    monkeypatch.setenv("AI_RUNTIME", "fake")
    started = played(many_lines(1))
    monkeypatch.setenv("AI_RUNTIME", "lambda")
    monkeypatch.setattr(pipeline, "get_ai_client", get_client)
    assert run(started) == "ready"
    pipeline_client: Any = seen[0]
    strong_assess_timeout_s = 45  # LLM_TIMEOUT_STRONG_S of services/ai (llm.md section 3)
    assert pipeline_client is not api_client
    assert pipeline.PIPELINE_AI_TIMEOUT_S == 150
    assert pipeline_client._client.meta.config.read_timeout >= pipeline.PIPELINE_AI_TIMEOUT_S
    assert pipeline_client._client.meta.config.read_timeout > strong_assess_timeout_s
    assert api_client._client.meta.config.read_timeout == 25
