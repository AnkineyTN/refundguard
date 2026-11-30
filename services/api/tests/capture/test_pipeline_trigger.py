"""`PipelineTrigger` (docs/contracts/api.md section 7): an asynchronous invoke with `{"shop_id", "request_id"}`."""

from __future__ import annotations

import json
from typing import Any

import boto3
import pytest
from botocore.exceptions import ReadTimeoutError
from botocore.stub import Stubber

from app.config import ConfigError, get_settings
from app.pipeline_trigger import (
    LambdaPipelineTrigger,
    PipelineStartError,
    RecordingPipelineTrigger,
    get_pipeline_trigger,
    reset_cache,
)

SHOP = "k7m4q2xa"
REQUEST = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"


def client() -> Any:
    return boto3.client("lambda", region_name="ap-southeast-2")


def test_the_recording_trigger_remembers_every_start_in_order() -> None:
    trigger = RecordingPipelineTrigger()
    trigger.start(SHOP, REQUEST)
    trigger.start("zzzzzzzz", "01KB2Y3J6Q8W4N5T7V9XAC0DEG")
    assert trigger.invocations == [
        {"shop_id": SHOP, "request_id": REQUEST},
        {"shop_id": "zzzzzzzz", "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEG"},
    ]


def test_the_lambda_trigger_invokes_the_pipeline_asynchronously() -> None:
    lambda_client = client()
    expected = {
        "FunctionName": "tk-test-pipeline",
        "InvocationType": "Event",
        "Payload": json.dumps({"shop_id": SHOP, "request_id": REQUEST}).encode("utf-8"),
    }
    with Stubber(lambda_client) as stubber:
        stubber.add_response("invoke", {"StatusCode": 202}, expected)
        LambdaPipelineTrigger("tk-test-pipeline", lambda_client).start(SHOP, REQUEST)
        stubber.assert_no_pending_responses()


def test_the_payload_holds_only_the_two_ids() -> None:
    lambda_client = client()
    seen: list[bytes] = []

    def capture(**params: Any) -> dict[str, Any]:
        seen.append(params["Payload"])
        return {"StatusCode": 202}

    lambda_client.invoke = capture
    LambdaPipelineTrigger("tk-test-pipeline", lambda_client).start(SHOP, REQUEST)
    assert json.loads(seen[0]) == {"shop_id": SHOP, "request_id": REQUEST}


def test_a_refused_invoke_is_a_start_error_without_the_aws_message() -> None:
    lambda_client = client()
    with Stubber(lambda_client) as stubber:
        stubber.add_client_error("invoke", "ResourceNotFoundException", "no function named secret-name", 404)
        with pytest.raises(PipelineStartError) as raised:
            LambdaPipelineTrigger("tk-test-pipeline", lambda_client).start(SHOP, REQUEST)
    assert "secret-name" not in str(raised.value)


def test_a_timeout_is_a_start_error(monkeypatch: pytest.MonkeyPatch) -> None:
    lambda_client = client()

    def time_out(**_: Any) -> None:
        raise ReadTimeoutError(endpoint_url="https://lambda.ap-southeast-2.amazonaws.com")

    monkeypatch.setattr(lambda_client, "invoke", time_out)
    with pytest.raises(PipelineStartError):
        LambdaPipelineTrigger("tk-test-pipeline", lambda_client).start(SHOP, REQUEST)


def test_the_lambda_trigger_needs_a_function_name() -> None:
    with pytest.raises(ConfigError):
        LambdaPipelineTrigger("", client())


def test_the_local_stage_records_even_when_a_name_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_cache()
    monkeypatch.setenv("PIPELINE_FUNCTION_NAME", "tk-test-pipeline")
    trigger = get_pipeline_trigger(get_settings())
    assert isinstance(trigger, RecordingPipelineTrigger)
    assert get_pipeline_trigger(get_settings()) is trigger


def test_a_deployed_stage_needs_the_function_name(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_cache()
    monkeypatch.setenv("STAGE", "prod")
    with pytest.raises(ConfigError, match="PIPELINE_FUNCTION_NAME"):
        get_pipeline_trigger(get_settings())
    monkeypatch.setenv("PIPELINE_FUNCTION_NAME", "tk-prod-pipeline")
    assert isinstance(get_pipeline_trigger(get_settings()), LambdaPipelineTrigger)
