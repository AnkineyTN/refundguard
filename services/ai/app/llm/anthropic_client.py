"""Anthropic adapter (docs/contracts/llm.md section 4, ``anthropic``). The only module that imports ``anthropic``.

One ``complete_json`` is one Messages API call, with no retries (the SDK client is built with
``max_retries=0``; the runner retries and logs every attempt). Request rules, from llm.md section 7:
structured outputs for the JSON, never ``temperature``, ``top_p``, ``top_k`` or ``tool_choice``,
``thinking: disabled`` only for the fast tier, and ``stop_reason`` checked before the content is read.

Nothing about a request may reach a log or a trace (llm.md section 1, AGENTS.md rule 9). This module writes no log
line of its own, but the SDK does: at DEBUG its ``anthropic._base_client`` logger prints the whole request body
(system prompt, complaint, base64 images), and ``ANTHROPIC_LOG=debug`` or a DEBUG root logger turns that on.
``silence_sdk_debug_logs`` therefore puts a filter on the SDK's loggers, at import time, that drops every record
below INFO. The SDK's tracing is switched off and the environment variables it cannot be told to ignore are refused
(see ``refuse_ambient_sdk_configuration``).
"""

from __future__ import annotations

import logging
import math
import os
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import anthropic

from app.llm.config import Effort, FallbackMode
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
from app.llm.schema import to_provider_schema
from app.llm.types import LLMCall, RawLLMResponse
from app.schemas.generated import LlmProvider, LlmTier

ANTHROPIC_API_BASE_URL = "https://api.anthropic.com"
"""Pinned so a base URL left in the process environment can never redirect the key somewhere else."""

# The SDK's own tracing is switched off. A client given any option ignores the ANTHROPIC_OPEN_TELEMETRY* environment
# variables, and one of them would copy prompts, complaints and images into trace spans (llm.md section 1: no content
# in logs).
SDK_OPEN_TELEMETRY: anthropic.OpenTelemetryOptions = {"traces": False, "propagation": False}

BETA_SERVER_SIDE_FALLBACK = "server-side-fallback-2026-07-01"

MAX_API_MESSAGE_CHARS = 200

_THINKING_ADAPTIVE = "adaptive (parameter not sent)"

# Environment variables the SDK applies to every request and cannot be told to ignore. Everything else it reads
# when it builds a client is overridden by an explicit argument in AnthropicClient.__init__ (API key, auth token,
# base URL, OpenTelemetry options) or does not touch a request made with an explicit key (webhook signing key, the
# profile and workload-identity variables). ANTHROPIC_CUSTOM_HEADERS is merged into the headers of every request
# after the authentication headers, so it can replace the API key or add beta flags, and every copy that
# ``with_options`` makes reads it again. Unsetting it for the length of the constructor would not help.
REFUSED_ENVIRONMENT_VARIABLES = ("ANTHROPIC_CUSTOM_HEADERS",)


def refuse_ambient_sdk_configuration() -> None:
    """Raise ``LLMConfigError`` while the environment holds a variable that would rewrite the request headers.

    The message names the variable and never shows its value, which may be a credential.
    """
    for name in REFUSED_ENVIRONMENT_VARIABLES:
        if os.environ.get(name, "").strip():
            raise LLMConfigError(
                f"{name} is set in the environment. The Anthropic SDK merges it into the headers of every request, "
                "after the API key, and has no option to ignore it. Unset it."
            )


class _DropDebugRecords(logging.Filter):
    """Lets INFO and above through. A filter, not ``setLevel``, because a level can be reset later on."""

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno >= logging.INFO


SDK_LOG_FILTER = _DropDebugRecords()


def sdk_logger_names() -> list[str]:
    """The SDK's loggers: every ``anthropic.*`` logger registered by ``import anthropic``, and the two it logs from.

    ``anthropic._base_client`` is the one that matters: its DEBUG record "Request options" holds the full request
    body. The others (``_response``, ``_tracing``, ``lib.*``) only log metadata and exception traces, but they get
    the same filter so a future SDK version cannot start logging content through one of them.
    """
    names = {"anthropic", "anthropic._base_client"}
    names.update(name for name in list(logging.root.manager.loggerDict) if name.startswith("anthropic."))
    return sorted(names)


def silence_sdk_debug_logs() -> tuple[str, ...]:
    """Drop every record below INFO from the SDK's loggers, and return their names. Safe to call again."""
    names = sdk_logger_names()
    for name in names:
        sdk_logger = logging.getLogger(name)
        if SDK_LOG_FILTER not in sdk_logger.filters:
            sdk_logger.addFilter(SDK_LOG_FILTER)
    return tuple(names)


FILTERED_SDK_LOGGERS = silence_sdk_debug_logs()
"""The loggers filtered when this module was imported."""


class AnthropicClient:
    provider: LlmProvider = LlmProvider.anthropic

    def __init__(
        self,
        api_key: str | None = None,
        *,
        fast_effort: Effort = "low",
        strong_effort: Effort = "low",
        strong_fallbacks: FallbackMode = "off",
        client: anthropic.Anthropic | None = None,
    ) -> None:
        """``api_key`` is passed straight to the SDK, which is told to ignore the environment for the key, the
        destination and its tracing. The one variable it cannot ignore, ``ANTHROPIC_CUSTOM_HEADERS``, makes this
        constructor raise ``LLMConfigError`` (``refuse_ambient_sdk_configuration``), and so does every call.

        ``client`` replaces the SDK client, for tests that use a fake one.
        """
        # Again here, not only at import: an SDK module imported later creates its logger then.
        silence_sdk_debug_logs()
        if client is None:
            if api_key is None or not api_key.strip():
                raise LLMConfigError("an Anthropic API key is required")
            refuse_ambient_sdk_configuration()
            client = anthropic.Anthropic(
                api_key=api_key,
                max_retries=0,
                base_url=ANTHROPIC_API_BASE_URL,
                open_telemetry=SDK_OPEN_TELEMETRY,
            )
        self._sdk = client
        self._fast_effort = fast_effort
        self._strong_effort = strong_effort
        self._strong_fallbacks = strong_fallbacks

    @property
    def sdk(self) -> anthropic.Anthropic:
        return self._sdk

    def complete_json(self, call: LLMCall) -> RawLLMResponse:
        # with_options() copies the client and the copy reads the environment again, so check on every call
        refuse_ambient_sdk_configuration()
        kwargs = self._request_kwargs(call)
        scoped = self._sdk.with_options(timeout=call.timeout_s)
        try:
            if self._uses_server_fallbacks(call.tier):
                response = scoped.beta.messages.create(betas=[BETA_SERVER_SIDE_FALLBACK], fallbacks="default", **kwargs)
            else:
                response = scoped.messages.create(**kwargs)
        except anthropic.AnthropicError as error:
            raise translate_sdk_error(error) from error
        return _read_response(response)

    def describe_request(self, call: LLMCall) -> dict[str, Any]:
        """The options a call is sent with (no prompt, no images), for the smoke script to print."""
        uses_fallbacks = self._uses_server_fallbacks(call.tier)
        return {
            "endpoint": "beta.messages.create" if uses_fallbacks else "messages.create",
            "model": call.model,
            "max_tokens": call.max_output_tokens,
            "effort": self._effort(call.tier),
            "thinking": "disabled" if call.tier is LlmTier.fast else _THINKING_ADAPTIVE,
            "betas": [BETA_SERVER_SIDE_FALLBACK] if uses_fallbacks else [],
            "fallbacks": "default" if uses_fallbacks else "off",
            "timeout_s": call.timeout_s,
            "images": len(call.images),
        }

    def _effort(self, tier: LlmTier) -> Effort:
        return self._fast_effort if tier is LlmTier.fast else self._strong_effort

    def _uses_server_fallbacks(self, tier: LlmTier) -> bool:
        return tier is LlmTier.strong and self._strong_fallbacks == "default"

    def _request_kwargs(self, call: LLMCall) -> dict[str, Any]:
        images: list[dict[str, Any]] = [
            {"type": "image", "source": {"type": "base64", "media_type": image.media_type, "data": image.data_b64}}
            for image in call.images
        ]
        kwargs: dict[str, Any] = {
            "model": call.model,
            "max_tokens": call.max_output_tokens,
            "system": call.system,
            "messages": [{"role": "user", "content": [*images, {"type": "text", "text": call.user_text}]}],
            "output_config": {
                "effort": self._effort(call.tier),
                "format": {"type": "json_schema", "schema": to_provider_schema(call.json_schema)},
            },
        }
        if call.tier is LlmTier.fast:
            # Sonnet 5.5 rejects "disabled" with a 400, so only the fast tier sends it.
            kwargs["thinking"] = {"type": "disabled"}
        return kwargs


def _read_response(response: Any) -> RawLLMResponse:
    """Turn a ``Message`` (or ``BetaMessage``) into text and token counts, or raise for refusals and cut-off answers."""
    input_tokens = int(response.usage.input_tokens)
    output_tokens = int(response.usage.output_tokens)
    served_model = str(response.model)
    billed: dict[str, Any] = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "served_model": served_model,
    }
    stop_reason = response.stop_reason
    if stop_reason == "refusal":
        # the policy category is a fixed label; the free-text explanation is deliberately left out
        category = getattr(getattr(response, "stop_details", None), "category", None)
        detail = f", category={category}" if category else ""
        raise LLMRefusedError(f"the model refused to answer (stop_reason=refusal{detail})", **billed)
    if stop_reason in ("max_tokens", "model_context_window_exceeded"):
        raise LLMBadOutputError(f"the answer was cut off (stop_reason={stop_reason})", **billed)
    for block in response.content:
        if getattr(block, "type", None) == "text":
            return RawLLMResponse(
                text=str(block.text), input_tokens=input_tokens, output_tokens=output_tokens, model=served_model
            )
    raise LLMBadOutputError("the response has no text block", **billed)


def translate_sdk_error(error: anthropic.AnthropicError) -> LLMError:
    """Map an SDK error to the LLM layer's error classes, in the order of docs/contracts/llm.md section 4.

    ``APITimeoutError`` is a subclass of ``APIConnectionError`` and so is tested first. The message holds the
    status, the error type and the request id; for client errors it also holds the API's own text (cut short),
    which names the offending parameter. Server-side bodies are never copied.
    """
    if isinstance(error, anthropic.APITimeoutError):
        return LLMTimeoutError("the request to the Anthropic API timed out")
    if isinstance(error, anthropic.RateLimitError):
        return LLMRateLimitError(
            _describe(error), retry_after_s=parse_retry_after(error.response.headers.get("retry-after"))
        )
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError | anthropic.NotFoundError):
        return LLMConfigError(_describe(error, with_api_text=True))
    if isinstance(error, anthropic.BadRequestError):
        return LLMBadRequestError(_describe(error, with_api_text=True))
    if isinstance(error, anthropic.InternalServerError):
        return LLMUnavailableError(_describe(error))
    if isinstance(error, anthropic.APIStatusError):
        if error.status_code >= 500:
            return LLMUnavailableError(_describe(error))
        return LLMBadRequestError(_describe(error, with_api_text=True))
    if isinstance(error, anthropic.APIConnectionError):
        return LLMUnavailableError("could not reach the Anthropic API")
    if isinstance(error, anthropic.CredentialsError):
        return LLMConfigError(f"the Anthropic credentials could not be used ({type(error).__name__})")
    # Anything else the SDK raises on its own (for example a response it could not parse) is treated as transient.
    return LLMUnavailableError(f"unexpected Anthropic SDK error ({type(error).__name__})")


def _describe(error: anthropic.APIStatusError, *, with_api_text: bool = False) -> str:
    parts = [f"Anthropic API error {error.status_code}"]
    if error.type:
        parts.append(f"type={error.type}")
    if error.request_id:
        parts.append(f"request_id={error.request_id}")
    text = " ".join(parts)
    if with_api_text:
        api_text = _api_message(error.body)
        if api_text:
            text += f": {api_text[:MAX_API_MESSAGE_CHARS]}"
    return text


def _api_message(body: object) -> str:
    if isinstance(body, dict):
        detail = body.get("error")
        if isinstance(detail, dict) and isinstance(detail.get("message"), str):
            return str(detail["message"])
    return ""


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    """Seconds from a ``retry-after`` header: a number, or an HTTP date. None when absent or unreadable."""
    if value is None or not value.strip():
        return None
    text = value.strip()
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
    if not math.isfinite(seconds):
        return None
    return max(0.0, seconds)
