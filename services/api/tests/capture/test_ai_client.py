"""`AiClient` (docs/contracts/ai.md section 2): the fake, the Lambda client (botocore Stubber) and the choice by
`AI_RUNTIME`."""

from __future__ import annotations

import io
import json
from typing import Any

import boto3
import pytest
from botocore.exceptions import ReadTimeoutError
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.ai_client import (
    AiUnavailable,
    FakeAiClient,
    LambdaAiClient,
    get_ai_client,
    reset_cache,
)
from app.config import ConfigError, get_settings
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiAssessRequest,
    AiCheckBeatRequest,
    AiClassifyRequest,
    AiErrorResponse,
    BeatCheckResult,
    ClassifyResult,
    ComplaintGroup,
    Verdict,
)
from tests.contract_schema import EXAMPLES, assert_matches_schema


def example(name: str) -> dict[str, Any]:
    loaded = json.loads((EXAMPLES / "valid" / name).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def classify_request(count: int = 1) -> AiClassifyRequest:
    return AiClassifyRequest.model_validate(
        {
            "schema_version": "1.0",
            "mode": "classify",
            "input": {
                "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF",
                "order_value_vnd": 500_000,
                "items": [
                    {
                        "item_id": f"i{number}",
                        "product_name": f"Món {number}",
                        "item_label": f"Món {number}",
                        "complaint_text": "Hàng bị vỡ khi nhận.",
                    }
                    for number in range(1, count + 1)
                ],
            },
        }
    )


CHECK = AiCheckBeatRequest.model_validate(example("ai_check_beat_request.docs.json"))
ASSESS = AiAssessRequest.model_validate(example("ai_assess_request.docs.json"))


# --------------------------------------------------------------------------------------------- fake


@pytest.mark.parametrize("count", [1, 3, 4, 5, 10])
def test_the_fake_challenge_follows_ai_md(count: int) -> None:
    result = FakeAiClient().classify(classify_request(count))
    assert isinstance(result, ClassifyResult)
    assert_matches_schema("classify_result", to_contract_json(result))
    assert result.challenge is not None
    beats = result.challenge.beats
    expected = -(-count // 4) + count + 1
    assert [beat.index for beat in beats] == list(range(1, expected + 1))
    assert beats[0].role.value == "overview" and beats[-1].role.value == "rotate"
    assert sum(1 for beat in beats if beat.role.value == "overview") == -(-count // 4)
    closeups = [beat.item_ids[0] for beat in beats if beat.role.value == "closeup"]
    assert sorted(closeups) == sorted(f"i{number}" for number in range(1, count + 1))
    assert all(len(beat.variants) == 2 for beat in beats)


def test_the_fake_counts_calls_by_mode() -> None:
    fake = FakeAiClient()
    fake.classify(classify_request())
    fake.check_beat(CHECK)
    fake.check_beat(CHECK)
    fake.assess(ASSESS)
    assert dict(fake.calls) == {"classify": 1, "check_beat": 2, "assess": 1}
    assert fake.total_calls == 4
    assert len(fake.requests["check_beat"]) == 2


def test_the_fake_answers_are_valid_contract_objects() -> None:
    fake = FakeAiClient()
    check = fake.check_beat(CHECK)
    verdict = fake.assess(ASSESS)
    assert isinstance(check, BeatCheckResult) and isinstance(verdict, Verdict)
    assert_matches_schema("beat_check_result", to_contract_json(check))
    assert_matches_schema("verdict", to_contract_json(verdict))
    assert verdict.item_id == ASSESS.input.item_id and verdict.model_tier == ASSESS.input.tier


def test_the_fake_classes_and_failures_are_steerable() -> None:
    fake = FakeAiClient()
    fake.groups["i1"] = ComplaintGroup.not_verifiable
    result = fake.classify(classify_request(2))
    assert isinstance(result, ClassifyResult)
    assert [item.group.value for item in result.classification.items] == ["not_verifiable", "physical_damage"]
    assert result.classification.items[0].damage_location_vi is None
    fake.fail_next("check_beat", AiUnavailable("down"))
    with pytest.raises(AiUnavailable):
        fake.check_beat(CHECK)
    assert isinstance(fake.check_beat(CHECK), BeatCheckResult)  # only the next call failed
    assert fake.calls["check_beat"] == 2  # the failed one was counted


def test_the_fake_reports_the_cost_it_is_told_to() -> None:
    fake = FakeAiClient()
    fake.cost_micros["classify"] = 4321
    result = fake.classify(classify_request())
    assert isinstance(result, ClassifyResult)
    assert [usage.cost_usd_micros for usage in result.classification.llm_usage] == [4321]


# ------------------------------------------------------------------------------------------- lambda


def lambda_client() -> Any:
    return boto3.client("lambda", region_name="ap-southeast-2")


def payload_of(request: Any) -> bytes:
    return json.dumps(to_contract_json(request), ensure_ascii=False).encode("utf-8")


def stream(document: Any) -> StreamingBody:
    raw = json.dumps(document).encode("utf-8") if not isinstance(document, bytes) else document
    return StreamingBody(io.BytesIO(raw), len(raw))


def invoke_response(document: Any, **extra: Any) -> dict[str, Any]:
    return {"StatusCode": 200, "Payload": stream(document), **extra}


def test_lambda_invokes_the_named_function_synchronously() -> None:
    client = lambda_client()
    request = classify_request()
    with Stubber(client) as stubber:
        stubber.add_response(
            "invoke",
            invoke_response(example("classify_result.physical-damage.json")),
            {"FunctionName": "tk-test-ai", "InvocationType": "RequestResponse", "Payload": payload_of(request)},
        )
        result = LambdaAiClient("tk-test-ai", client).classify(request)
        stubber.assert_no_pending_responses()
    assert isinstance(result, ClassifyResult) and result.classification.items[0].item_id == "i1"


def test_lambda_returns_each_mode_by_its_own_model() -> None:
    client = lambda_client()
    ai = LambdaAiClient("tk-test-ai", client)
    with Stubber(client) as stubber:
        stubber.add_response("invoke", invoke_response(example("beat_check_result.pass.json")))
        stubber.add_response("invoke", invoke_response(example("verdict.trusted.json")))
        assert isinstance(ai.check_beat(CHECK), BeatCheckResult)
        assert isinstance(ai.assess(ASSESS), Verdict)


def test_lambda_returns_an_error_response_as_a_value() -> None:
    client = lambda_client()
    with Stubber(client) as stubber:
        stubber.add_response("invoke", invoke_response(example("ai_error_response.timeout.json")))
        answer = LambdaAiClient("tk-test-ai", client).check_beat(CHECK)
    assert isinstance(answer, AiErrorResponse) and answer.error.llm_usage is not None


def test_lambda_function_error_is_unavailable() -> None:
    client = lambda_client()
    with Stubber(client) as stubber:
        stubber.add_response(
            "invoke", invoke_response({"errorMessage": "boom", "errorType": "Exception"}, FunctionError="Unhandled")
        )
        with pytest.raises(AiUnavailable):
            LambdaAiClient("tk-test-ai", client).classify(classify_request())


def test_lambda_call_error_is_unavailable() -> None:
    client = lambda_client()
    with Stubber(client) as stubber:
        stubber.add_client_error("invoke", "ResourceNotFoundException", "no such function: secret-name", 404)
        with pytest.raises(AiUnavailable) as raised:
            LambdaAiClient("tk-test-ai", client).classify(classify_request())
    assert "secret-name" not in str(raised.value)


def test_lambda_timeout_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    client = lambda_client()

    def time_out(**_: Any) -> None:
        raise ReadTimeoutError(endpoint_url="https://lambda.ap-southeast-2.amazonaws.com")

    monkeypatch.setattr(client, "invoke", time_out)
    with pytest.raises(AiUnavailable):
        LambdaAiClient("tk-test-ai", client).check_beat(CHECK)


@pytest.mark.parametrize("answer", [b"not json", b"[1, 2]", b'{"schema_version": "1.0"}', b'{"error": 5}'])
def test_lambda_answer_that_cannot_be_read_is_unavailable(answer: bytes) -> None:
    client = lambda_client()
    with Stubber(client) as stubber:
        stubber.add_response("invoke", invoke_response(answer))
        with pytest.raises(AiUnavailable):
            LambdaAiClient("tk-test-ai", client).classify(classify_request())


def test_lambda_needs_a_function_name() -> None:
    with pytest.raises(ConfigError):
        LambdaAiClient("", lambda_client())


# ----------------------------------------------------------------------------------------- choosing


def test_the_client_follows_ai_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_cache()
    assert isinstance(get_ai_client(), FakeAiClient)
    assert get_ai_client() is get_ai_client()  # one per process

    monkeypatch.setenv("AI_RUNTIME", "lambda")
    with pytest.raises(ConfigError):
        get_ai_client(get_settings())  # no AI_FUNCTION_NAME
    monkeypatch.setenv("AI_FUNCTION_NAME", "tk-test-ai")
    assert isinstance(get_ai_client(get_settings()), LambdaAiClient)

    monkeypatch.setenv("AI_RUNTIME", "agentcore")
    with pytest.raises(ConfigError, match="agentcore AiClient arrives with C3b"):
        get_ai_client(get_settings())
