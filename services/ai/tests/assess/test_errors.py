"""A failing model or an unreadable image raises ``AssessError`` with a code and the usage of every attempt."""

from __future__ import annotations

import pytest

from app.assess import AssessError
from app.llm.fake import (
    FakeBadJSON,
    FakeJSON,
    FakeRateLimited,
    FakeRefused,
    FakeReply,
    FakeTimeout,
    FakeUnavailable,
)
from app.schemas.generated import AiErrorCode, AiErrorResponse
from tests.assess.helpers import StubReader, make_input, observations, run_assess, schema_errors

WRONG_SHAPE = FakeJSON({"same_object": "yes"})


@pytest.mark.parametrize(
    ("script", "code", "attempts"),
    [
        pytest.param([FakeTimeout()] * 3, AiErrorCode.llm_timeout, 3, id="timeout"),
        pytest.param([FakeRateLimited(retry_after_s=1)] * 3, AiErrorCode.llm_rate_limited, 3, id="429"),
        pytest.param([FakeUnavailable()] * 3, AiErrorCode.llm_unavailable, 3, id="5xx"),
        pytest.param([FakeRefused(input_tokens=6000, output_tokens=0)], AiErrorCode.llm_refused, 1, id="refused"),
        pytest.param([FakeBadJSON(), FakeBadJSON()], AiErrorCode.llm_bad_output, 2, id="json-wrong-twice"),
        pytest.param([WRONG_SHAPE, WRONG_SHAPE], AiErrorCode.llm_bad_output, 2, id="schema-wrong-twice"),
        pytest.param([FakeBadJSON(), WRONG_SHAPE], AiErrorCode.llm_bad_output, 2, id="json-then-schema-wrong"),
    ],
)
def test_a_model_failure_raises_a_coded_error_with_the_usage_of_every_attempt(
    script: list[FakeReply], code: AiErrorCode, attempts: int
) -> None:
    with pytest.raises(AssessError) as caught:
        run_assess(make_input(), script=script)
    error = caught.value
    assert error.code == code
    assert error.message
    assert len(error.usages) == attempts
    assert [u.attempt for u in error.usages] == list(range(1, attempts + 1))
    assert all(not u.ok and u.error_code == code for u in error.usages[-1:])
    assert all(u.task.value == "assess" for u in error.usages)


def test_a_refusal_still_reports_the_tokens_that_were_billed() -> None:
    with pytest.raises(AssessError) as caught:
        run_assess(make_input(), script=[FakeRefused(input_tokens=6000, output_tokens=5)])
    [usage] = caught.value.usages
    assert (usage.input_tokens, usage.output_tokens) == (6000, 5)


def test_the_error_fits_an_ai_error_response() -> None:
    with pytest.raises(AssessError) as caught:
        run_assess(make_input(), script=[FakeTimeout()] * 3)
    error = caught.value
    response = AiErrorResponse.model_validate(
        {
            "schema_version": "1.0",
            "error": {
                "code": error.code.value,
                "message": error.message,
                "llm_usage": [u.model_dump(mode="json") for u in error.usages],
            },
        }
    )
    assert len(response.error.llm_usage) == 3


def test_a_transient_error_then_a_good_answer_still_gives_a_verdict_with_every_attempt_billed() -> None:
    verdict, client, _ = run_assess(make_input(), script=[FakeRateLimited(), FakeJSON(observations())])
    assert len(client.calls) == 2
    assert [(u.attempt, u.ok) for u in verdict.llm_usage] == [(1, False), (2, True)]
    assert verdict.llm_usage[0].error_code == AiErrorCode.llm_rate_limited
    assert schema_errors(verdict) == []


def test_bad_json_once_then_good_gives_a_verdict_after_one_retry() -> None:
    verdict, client, _ = run_assess(make_input(), script=[FakeBadJSON(), FakeJSON(observations())])
    assert len(client.calls) == 2
    assert "did not match the required JSON schema" in client.calls[1].user_text
    assert [(u.attempt, u.ok) for u in verdict.llm_usage] == [(1, False), (2, True)]


def test_a_frame_the_reader_cannot_read_is_an_internal_error_before_any_model_call() -> None:
    inp = make_input()
    reader = StubReader(broken={inp.reference_image_keys[0]: KeyError("missing")})
    with pytest.raises(AssessError) as caught:
        run_assess(inp, reader=reader)
    assert caught.value.code == AiErrorCode.internal_error
    assert caught.value.usages == []


def test_bytes_that_are_not_a_picture_are_an_internal_error() -> None:
    with pytest.raises(AssessError) as caught:
        run_assess(make_input(), reader=StubReader(data=b"not an image"))
    assert caught.value.code == AiErrorCode.internal_error


def test_two_beats_with_the_same_role_are_bad_input() -> None:
    def duplicate(raw: dict) -> None:  # type: ignore[type-arg]
        raw["beats"][2]["role"] = "closeup"

    with pytest.raises(AssessError) as caught:
        run_assess(make_input(duplicate))
    assert caught.value.code == AiErrorCode.bad_input
