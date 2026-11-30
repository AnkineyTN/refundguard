"""Shared by the entrypoint tests: the documented example requests, runners and the contract checks."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from app.llm.errors import LLMRateLimitError, LLMTimeoutError
from app.llm.fake import FakeJSON, FakeLLMClient, fake_runner
from app.llm.runner import LLMRunner
from tests.assess.helpers import VERDICT_VALIDATOR, StubReader, observations
from tests.challenge.helpers import contract_errors
from tests.check_beat.helpers import jpeg, passing
from tests.classify.helpers import model_answer, runner_that_raises

EXAMPLES = Path(__file__).resolve().parents[4] / "contracts" / "examples" / "valid"

SECRET_COMPLAINT = "SECRET-COMPLAINT-TEXT-4711"
SECRET_PRODUCT = "SECRET-PRODUCT-NAME-4711"
SECRET_KEY = "frames/SECRET-S3-KEY-4711/x.jpg"


def example(name: str) -> dict[str, Any]:
    """A deep copy of ``contracts/examples/valid/<name>.json``."""
    return copy.deepcopy(json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8")))


def classify_request() -> dict[str, Any]:
    return example("ai_classify_request.docs")


def check_beat_request() -> dict[str, Any]:
    return example("ai_check_beat_request.docs")


def assess_request() -> dict[str, Any]:
    return example("ai_assess_request.docs")


def classify_runner() -> LLMRunner:
    """Answers the three items of ``ai_classify_request.docs``: (a), (a), (c)."""
    answer = model_answer(3, {2: {"group": "not_verifiable", "damage_location_vi": None}})
    return fake_runner(FakeLLMClient(script={"classify": [FakeJSON(answer)]}))


def check_beat_runner() -> LLMRunner:
    return fake_runner(FakeLLMClient(script={"check_beat": [FakeJSON(passing("closeup"))]}))


def assess_runner() -> LLMRunner:
    return fake_runner(FakeLLMClient(script={"assess": [FakeJSON(observations())]}))


def timeout_runner() -> LLMRunner:
    """A model that times out on every attempt (the runner retries, then gives up)."""
    runner, _client = runner_that_raises(lambda: LLMTimeoutError("timeout"))
    return runner


def rate_limited_runner() -> LLMRunner:
    """A model that answers 429 on every attempt (the runner retries, then gives up)."""
    runner, _client = runner_that_raises(lambda: LLMRateLimitError("429"))
    return runner


def frames() -> StubReader:
    """A reader that gives a small JPEG for any key."""
    return StubReader(data=jpeg((90, 90, 90)))


def contract_def_errors(def_name: str, data: Any) -> list[str]:
    """Violations of ``#/$defs/<def_name>`` in the contract bundle; the verdict also gets its ajv-only rules."""
    if def_name == "verdict":
        return [error.message for error in VERDICT_VALIDATOR.iter_errors(data)]
    return contract_errors(def_name, data)
