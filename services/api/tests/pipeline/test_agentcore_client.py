"""`AgentCoreAiClient` (C3b): `InvokeAgentRuntime` with the envelope of ai.md section 2, and the choice by `AI_RUNTIME`."""

from __future__ import annotations

import io
import json
from typing import Any

import boto3
import pytest
from botocore.exceptions import ReadTimeoutError
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.agentcore_client import AgentCoreAiClient
from app.ai_client import AiUnavailable, FakeAiClient, LambdaAiClient, get_ai_client, reset_cache
from app.config import ConfigError, get_settings
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiAssessRequest,
    AiCheckBeatRequest,
    AiClassifyRequest,
    AiErrorResponse,
    BeatCheckResult,
    ClassifyResult,
    Verdict,
)
from tests.contract_schema import EXAMPLES

ARN = "arn:aws:bedrock-agentcore:ap-southeast-2:123456789012:runtime/tk_ai-AbCdEfGhIj"


def example(name: str) -> dict[str, Any]:
    loaded = json.loads((EXAMPLES / "valid" / name).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


ASSESS = AiAssessRequest.model_validate(example("ai_assess_request.docs.json"))
CHECK = AiCheckBeatRequest.model_validate(example("ai_check_beat_request.docs.json"))
CLASSIFY = AiClassifyRequest.model_validate(example("ai_classify_request.docs.json"))


def runtime_client() -> Any:
    return boto3.client("bedrock-agentcore", region_name="ap-southeast-2")


def answer_of(body: bytes, status: int = 200) -> dict[str, Any]:
    return {
        "runtimeSessionId": "s" * 36,
        "contentType": "application/json",
        "response": StreamingBody(io.BytesIO(body), len(body)),
        "statusCode": status,
    }


def expected_params(request: Any) -> dict[str, Any]:
    return {
        "agentRuntimeArn": ARN,
        "runtimeSessionId": _Any36(),
        "contentType": "application/json",
        "accept": "application/json",
        "payload": json.dumps(to_contract_json(request), ensure_ascii=False).encode("utf-8"),
    }


class _Any36:
    """Matches a session id of the length the API requires (33 to 256 characters)."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, str) and 33 <= len(other) <= 256

    def __hash__(self) -> int:
        return 0


def test_assess_sends_the_envelope_and_returns_the_verdict() -> None:
    client = runtime_client()
    with Stubber(client) as stubber:
        stubber.add_response(
            "invoke_agent_runtime",
            answer_of(json.dumps(example("verdict.trusted.json")).encode()),
            expected_params(ASSESS),
        )
        verdict = AgentCoreAiClient(ARN, client).assess(ASSESS)
        stubber.assert_no_pending_responses()
    assert isinstance(verdict, Verdict)
    assert verdict.label.value == "trusted"


def test_check_beat_and_classify_use_the_same_door() -> None:
    client = runtime_client()
    with Stubber(client) as stubber:
        stubber.add_response(
            "invoke_agent_runtime",
            answer_of(json.dumps(example("beat_check_result.pass.json")).encode()),
            expected_params(CHECK),
        )
        stubber.add_response(
            "invoke_agent_runtime",
            answer_of(json.dumps(example("classify_result.physical-damage.json")).encode()),
            expected_params(CLASSIFY),
        )
        agent = AgentCoreAiClient(ARN, client)
        assert isinstance(agent.check_beat(CHECK), BeatCheckResult)
        assert isinstance(agent.classify(CLASSIFY), ClassifyResult)


def test_an_error_answer_comes_back_as_an_error_response_with_its_usage() -> None:
    client = runtime_client()
    with Stubber(client) as stubber:
        stubber.add_response(
            "invoke_agent_runtime", answer_of(json.dumps(example("ai_error_response.timeout.json")).encode())
        )
        answer = AgentCoreAiClient(ARN, client).assess(ASSESS)
    assert isinstance(answer, AiErrorResponse)
    assert len(answer.error.llm_usage) == 3


def test_each_call_has_its_own_session_id() -> None:
    client = runtime_client()
    seen: list[str] = []

    def record(params: dict[str, Any], **_: Any) -> None:
        seen.append(params["runtimeSessionId"])

    client.meta.events.register("provide-client-params.bedrock-agentcore.InvokeAgentRuntime", record)
    with Stubber(client) as stubber:
        for _ in range(2):
            stubber.add_response(
                "invoke_agent_runtime", answer_of(json.dumps(example("verdict.trusted.json")).encode())
            )
        agent = AgentCoreAiClient(ARN, client)
        agent.assess(ASSESS)
        agent.assess(ASSESS)
    assert len(seen) == 2 and seen[0] != seen[1]


def test_a_failed_invoke_is_unavailable_and_the_message_holds_no_payload() -> None:
    client = runtime_client()
    with Stubber(client) as stubber:
        stubber.add_client_error("invoke_agent_runtime", "ThrottlingException", "slow down", 429)
        with pytest.raises(AiUnavailable) as raised:
            AgentCoreAiClient(ARN, client).assess(ASSESS)
    assert "ThrottlingException" in str(raised.value)
    assert ASSESS.input.complaint_text not in str(raised.value)


def test_a_timeout_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    client = runtime_client()

    def time_out(**_: Any) -> None:
        raise ReadTimeoutError(endpoint_url="https://bedrock-agentcore.ap-southeast-2.amazonaws.com")

    monkeypatch.setattr(client, "invoke_agent_runtime", time_out)
    with pytest.raises(AiUnavailable):
        AgentCoreAiClient(ARN, client).assess(ASSESS)


@pytest.mark.parametrize(
    "answer",
    [
        answer_of(b'{"x": 1}', status=500),
        answer_of(b"not json"),
        answer_of(b"[1, 2]"),
        answer_of(b'{"schema_version": "1.0"}'),
        answer_of(b'{"error": 5}'),
        {"contentType": "application/json", "statusCode": 200},
    ],
)
def test_an_answer_that_cannot_be_read_is_unavailable(answer: dict[str, Any]) -> None:
    client = runtime_client()
    with Stubber(client) as stubber:
        stubber.add_response("invoke_agent_runtime", answer)
        with pytest.raises(AiUnavailable):
            AgentCoreAiClient(ARN, client).assess(ASSESS)


def test_it_needs_a_runtime_arn() -> None:
    with pytest.raises(ConfigError, match="AI_AGENT_RUNTIME_ARN"):
        AgentCoreAiClient("", runtime_client())


# ----------------------------------------------------------------------------------------- choosing


def test_get_ai_client_returns_the_client_of_ai_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_cache()
    assert type(get_ai_client(get_settings())) is FakeAiClient

    monkeypatch.setenv("AI_RUNTIME", "lambda")
    monkeypatch.setenv("AI_FUNCTION_NAME", "tk-test-ai")
    assert type(get_ai_client(get_settings())) is LambdaAiClient

    monkeypatch.setenv("AI_RUNTIME", "agentcore")
    monkeypatch.setenv("AI_FUNCTION_NAME", "")
    with pytest.raises(ConfigError, match="AI_AGENT_RUNTIME_ARN"):
        get_ai_client(get_settings())
    monkeypatch.setenv("AI_AGENT_RUNTIME_ARN", ARN)
    chosen = get_ai_client(get_settings())
    assert type(chosen) is AgentCoreAiClient
    assert get_ai_client(get_settings()) is chosen  # one per container
    reset_cache()
