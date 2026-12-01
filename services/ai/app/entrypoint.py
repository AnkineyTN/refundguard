"""The one entrypoint of the AI function (docs/contracts/ai.md sections 1 and 2).

The same code answers in Lambda (``handler``, for ``AiFunction``) and on AgentCore Runtime
(``app.agentcore_app``). A request is the envelope of ``ai.md`` section 2; ``mode`` picks ``classify``,
``check_beat``, ``assess``, ``extra_beat`` (P1; it calls no model) or ``assistant`` (P1; one round of the seller assistant). This
module only routes, validates and wraps: scores, labels and rules stay in the five packages.

``handle`` is pure: it takes the runner and the frame reader as arguments, reads no environment variable and calls
no AWS service. It never raises. Every failure is an ``AiErrorResponse`` whose message names the kind of error and
nothing from the payload (complaint text, product names, labels, S3 keys). A model error of ``classify`` is not a
failure: ``classify`` falls back by itself and its result is returned as it is.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ValidationError

from app.assess import AssessError, assess
from app.assistant import AssistantError, assistant
from app.challenge import ChallengeError
from app.check_beat import BeatCheckError, FrameReader, check_beat
from app.classify import classify
from app.extra import ExtraBeatError, extra_beat
from app.llm.runner import LLMRunner
from app.runtime import AiRuntime, LazyRuntime, start
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiAssessRequest,
    AiAssistantRequest,
    AiCheckBeatRequest,
    AiClassifyRequest,
    AiError,
    AiErrorCode,
    AiErrorResponse,
    AiExtraBeatRequest,
    LlmUsage,
)

logger = logging.getLogger(__name__)

MAX_REPORTED_PATHS = 5
UNKNOWN_MODE = "unknown"

_CODE_TEXT: dict[AiErrorCode, str] = {
    AiErrorCode.bad_input: "the request is not valid",
    AiErrorCode.llm_bad_output: "the model gave no valid answer",
    AiErrorCode.llm_timeout: "the model timed out",
    AiErrorCode.llm_rate_limited: "the model is rate limited",
    AiErrorCode.llm_unavailable: "the model is unavailable",
    AiErrorCode.llm_refused: "the model refused to answer",
    AiErrorCode.llm_bad_request: "the model provider rejected the request",
    AiErrorCode.llm_config: "the model is not configured correctly",
    AiErrorCode.internal_error: "internal error",
}


class _Failure(Exception):
    """Carries an error response out of a mode."""

    def __init__(self, code: AiErrorCode, text: str, usages: Sequence[LlmUsage] = ()) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.usages = list(usages)


def error_response(code: AiErrorCode, message: str, usages: Sequence[LlmUsage] = ()) -> dict[str, Any]:
    """A valid ``AiErrorResponse`` as a JSON-compatible dict."""
    response = AiErrorResponse(
        schema_version="1.0",
        error=AiError(code=code, message=message[:500] or code.value, llm_usage=list(usages)),
    )
    return to_contract_json(response)


def _run_classify(
    request: AiClassifyRequest, runner: LLMRunner, frames: FrameReader
) -> tuple[BaseModel, list[LlmUsage]]:
    try:
        result = classify(request.input, runner)
    except ChallengeError as error:
        raise _Failure(AiErrorCode.bad_input, "classify: the items cannot be turned into a challenge") from error
    return result, list(result.classification.llm_usage)


def _run_check_beat(
    request: AiCheckBeatRequest, runner: LLMRunner, frames: FrameReader
) -> tuple[BaseModel, list[LlmUsage]]:
    try:
        result = check_beat(request.input, runner, images=frames)
    except BeatCheckError as error:
        raise _Failure(error.code, f"check_beat: {_CODE_TEXT[error.code]}", error.usages) from error
    return result, list(result.llm_usage)


def _run_assess(request: AiAssessRequest, runner: LLMRunner, frames: FrameReader) -> tuple[BaseModel, list[LlmUsage]]:
    try:
        result = assess(request.input, runner, images=frames)
    except AssessError as error:
        raise _Failure(error.code, f"assess: {_CODE_TEXT[error.code]}", error.usages) from error
    return result, list(result.llm_usage)


def _run_extra_beat(
    request: AiExtraBeatRequest, runner: LLMRunner, frames: FrameReader
) -> tuple[BaseModel, list[LlmUsage]]:
    """No model, no image, no table: the runner and the frame reader are not used."""
    try:
        result = extra_beat(request.input)
    except ExtraBeatError as error:
        raise _Failure(AiErrorCode.bad_input, f"extra_beat: {error.message}") from error
    except ChallengeError as error:
        raise _Failure(AiErrorCode.bad_input, "extra_beat: the item cannot be turned into a beat") from error
    return result, []


def _run_assistant(
    request: AiAssistantRequest, runner: LLMRunner, frames: FrameReader
) -> tuple[BaseModel, list[LlmUsage]]:
    """One round of the seller assistant. It reads no image: the frame reader is not used."""
    try:
        result = assistant(request.input, runner)
    except AssistantError as error:
        raise _Failure(error.code, f"assistant: {_CODE_TEXT[error.code]}", error.usages) from error
    return result, list(result.llm_usage)


_MODES: dict[str, tuple[type[BaseModel], Callable[..., tuple[BaseModel, list[LlmUsage]]]]] = {
    "classify": (AiClassifyRequest, _run_classify),
    "check_beat": (AiCheckBeatRequest, _run_check_beat),
    "assess": (AiAssessRequest, _run_assess),
    "extra_beat": (AiExtraBeatRequest, _run_extra_beat),
    "assistant": (AiAssistantRequest, _run_assistant),
}


def _describe_invalid(error: ValidationError) -> str:
    """The paths of the fields that are wrong, never their values or the names of unexpected fields."""
    paths: list[str] = []
    for problem in error.errors(include_input=False, include_url=False, include_context=False):
        location = list(problem["loc"])
        if problem["type"] == "extra_forbidden":
            location = [*location[:-1], "(unexpected field)"]
        path = ".".join(str(part) for part in location) or "(root)"
        if path not in paths:
            paths.append(path)
    shown = paths[:MAX_REPORTED_PATHS]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ""
    return f"invalid fields: {', '.join(shown)}{more}"


def _dispatch(payload: object, runner: LLMRunner, frames: FrameReader) -> tuple[str, dict[str, Any], list[LlmUsage]]:
    """``(mode, response, usages)``. ``mode`` is ``unknown`` when the payload does not name a known one."""
    mode = UNKNOWN_MODE
    try:
        if not isinstance(payload, Mapping):
            raise _Failure(AiErrorCode.bad_input, "the request is not a JSON object")
        raw_mode = payload.get("mode")
        if not isinstance(raw_mode, str) or raw_mode not in _MODES:
            raise _Failure(
                AiErrorCode.bad_input,
                "mode is missing or not one of classify, check_beat, assess, extra_beat, assistant",
            )
        mode = raw_mode
        request_model, run = _MODES[mode]
        try:
            request = request_model.model_validate(dict(payload))
        except ValidationError as error:
            raise _Failure(AiErrorCode.bad_input, _describe_invalid(error)) from None
        result, usages = run(request, runner, frames)
        return mode, to_contract_json(result), usages
    except _Failure as failure:
        return mode, error_response(failure.code, failure.text, failure.usages), failure.usages
    except Exception as error:  # noqa: BLE001  a bug: the type is enough to find it, the message may hold payload text
        logger.error("unexpected_error mode=%s type=%s", mode, type(error).__name__)
        return mode, error_response(AiErrorCode.internal_error, "unexpected internal error"), []


def _log_request(mode: str, response: Mapping[str, Any], usages: Sequence[LlmUsage], started: float) -> None:
    error = response.get("error")
    outcome = "ok" if error is None else str(error["code"])
    extra = ""
    if mode == "assistant" and error is None:
        # Only the kind of step and a count, never the question, the answer or a tool result.
        extra = f" kind={response.get('kind')} tool_calls={len(response.get('calls') or [])}"
    logger.info(
        "ai_request mode=%s outcome=%s latency_ms=%d llm_calls=%d cost_usd_micros=%d%s",
        mode,
        outcome,
        round((time.monotonic() - started) * 1000),
        len(usages),
        sum(usage.cost_usd_micros for usage in usages),
        extra,
    )


def handle(payload: object, *, runner: LLMRunner, frames: FrameReader) -> dict[str, Any]:
    """Answer one request of the envelope. Returns a result, or an ``AiErrorResponse``; never raises."""
    started = time.monotonic()
    mode, response, usages = _dispatch(payload, runner, frames)
    _log_request(mode, response, usages, started)
    return response


def _start_from_environment() -> AiRuntime:
    return start(os.environ)


RUNTIME = LazyRuntime(_start_from_environment)
"""Started on the first request of a container; a failed start is retried by the next request."""


def serve(payload: object) -> dict[str, Any]:
    """``handle`` with the runtime of this container. Shared by Lambda and AgentCore."""
    runtime = RUNTIME.get()
    if runtime is None:
        started = time.monotonic()
        mode = UNKNOWN_MODE
        try:
            if isinstance(payload, Mapping) and isinstance(payload.get("mode"), str) and payload["mode"] in _MODES:
                mode = payload["mode"]
        except Exception:  # noqa: BLE001  a hostile payload only costs the mode name in the log line
            mode = UNKNOWN_MODE
        response = error_response(AiErrorCode.internal_error, "the function is not configured correctly")
        _log_request(mode, response, [], started)
        return response
    return handle(payload, runner=runtime.runner, frames=runtime.frames)


def handler(event: Any, context: Any) -> dict[str, Any]:
    """The handler of the Lambda ``AiFunction``: the event is the request itself (synchronous invoke)."""
    return serve(event)
