"""What the LLM layer produces fits the shared JSON Schemas in contracts/ (usage rows and the AI error envelope)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from app.llm.errors import (
    LLMBadOutputError,
    LLMBadRequestError,
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.llm.fake import FakeBadJSON, FakeJSON, FakeLLMClient, FakeRefused, FakeTimeout, FakeUnavailable
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import LlmTask
from tests.llm.helpers import GOOD, HAIKU, SONNET, Answer, ScriptedClient, build_runner, raw

REPO_ROOT = Path(__file__).resolve().parents[4]
BUNDLE = json.loads((REPO_ROOT / "contracts" / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))


def validator(def_name: str) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator({"$ref": f"#/$defs/{def_name}", "$defs": BUNDLE["$defs"]})


def error_envelope(error: LLMError) -> dict[str, Any]:
    """The ``AiErrorResponse`` the AI entrypoint builds from an error of the LLM layer."""
    return {
        "schema_version": "1.0",
        "error": {
            "code": error.code.value,
            "message": str(error),
            "llm_usage": [to_contract_json(usage) for usage in error.usages],
        },
    }


def test_usage_rows_of_a_successful_run_fit_the_contract_schema() -> None:
    fake = FakeLLMClient(
        script={"check_beat": [FakeTimeout(), FakeBadJSON(), FakeJSON(GOOD, input_tokens=1500, output_tokens=200)]},
        served_model=HAIKU,
    )
    runner, _ = build_runner(fake)
    result = runner.run(task=LlmTask.check_beat, output_model=Answer, system="s", user_text="u")
    assert len(result.usages) == 3
    for usage in result.usages:
        validator("llm_usage").validate(to_contract_json(usage))


@pytest.mark.parametrize(
    "steps",
    [
        [LLMTimeoutError("t")] * 3,
        [LLMUnavailableError("u")] * 3,
        [LLMRateLimitError("r", retry_after_s=1.0)] * 3,
        [LLMBadOutputError("b")] * 2,
        [LLMRefusedError("refused", input_tokens=7180, output_tokens=40, served_model=SONNET)],
        [LLMBadRequestError("bad request")],
        [LLMConfigError("no key")],
        [raw("{not json")] * 2,
    ],
    ids=["timeout", "unavailable", "rate-limit", "bad-output", "refusal", "bad-request", "config", "bad-json"],
)
def test_every_failure_makes_a_valid_ai_error_response(steps: list[Any]) -> None:
    runner, _ = build_runner(ScriptedClient(steps))
    with pytest.raises(LLMError) as info:
        runner.run(task=LlmTask.assess, output_model=Answer, system="s", user_text="u")
    envelope = error_envelope(info.value)
    validator("ai_error_response").validate(envelope)
    assert envelope["error"]["llm_usage"], "the cost of the failed attempts must reach the caller"


def test_the_fake_failures_make_valid_envelopes_too() -> None:
    for reply in (FakeRefused(input_tokens=10, output_tokens=1), FakeUnavailable(), FakeTimeout()):
        runner, _ = build_runner(FakeLLMClient(script={"classify": [reply] * 3}))
        with pytest.raises(LLMError) as info:
            runner.run(task=LlmTask.classify, output_model=Answer, system="s", user_text="u")
        validator("ai_error_response").validate(error_envelope(info.value))


def test_an_error_message_is_never_empty_and_never_over_500_characters() -> None:
    assert str(LLMTimeoutError()) == "llm_timeout"
    assert LLMConfigError("   ").message == "llm_config"
    assert len(str(LLMBadRequestError("x" * 5000))) == 500
    assert LLMRateLimitError().message == "llm_rate_limited"
    for error in (LLMTimeoutError(), LLMBadRequestError("y" * 900)):
        validator("ai_error").validate({"code": error.code.value, "message": str(error), "llm_usage": []})
