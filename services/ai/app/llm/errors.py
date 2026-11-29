"""Errors of the LLM layer (docs/contracts/llm.md section 2).

Every error derives from ``LLMError`` and carries ``code`` (an ``AiErrorCode``) and ``usages``: one
``LlmUsage`` row per attempt made before the failure, so the caller can still add up the cost.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar

from app.schemas.generated import AiErrorCode, LlmUsage

MAX_MESSAGE_CHARS = 500
"""The longest ``AiError.message`` the contract allows (contracts/ai-envelope.schema.json)."""


class LLMError(Exception):
    """Base class of every error raised by the LLM layer.

    ``message`` is never empty and never longer than 500 characters, so it can go straight into
    ``AiError.message``. ``input_tokens``, ``output_tokens`` and ``served_model`` describe a response the API
    already produced when the call is still judged a failure (a refusal, an answer cut at ``max_tokens``).
    An adapter fills them in so the runner can bill that attempt in its usage row.
    """

    code: ClassVar[AiErrorCode] = AiErrorCode.internal_error

    def __init__(
        self,
        message: str = "",
        *,
        usages: Sequence[LlmUsage] | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        served_model: str | None = None,
    ) -> None:
        message = (message.strip() or self.code.value)[:MAX_MESSAGE_CHARS]
        super().__init__(message)
        self.message = message
        self.usages: list[LlmUsage] = list(usages) if usages else []
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.served_model = served_model


class LLMTimeoutError(LLMError):
    """The call did not finish in time. The runner retries."""

    code = AiErrorCode.llm_timeout


class LLMRateLimitError(LLMError):
    """HTTP 429. ``retry_after_s`` is the server's hint, if it sent one. The runner retries."""

    code = AiErrorCode.llm_rate_limited

    def __init__(
        self,
        message: str = "",
        *,
        retry_after_s: float | None = None,
        usages: Sequence[LlmUsage] | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        served_model: str | None = None,
    ) -> None:
        super().__init__(
            message,
            usages=usages,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            served_model=served_model,
        )
        self.retry_after_s = retry_after_s


class LLMUnavailableError(LLMError):
    """5xx or a lost connection. The runner retries."""

    code = AiErrorCode.llm_unavailable


class LLMBadOutputError(LLMError):
    """The answer is not valid JSON, does not match the schema, or was cut off. The runner retries once."""

    code = AiErrorCode.llm_bad_output


class LLMRefusedError(LLMError):
    """The model refused to answer. Never retried."""

    code = AiErrorCode.llm_refused


class LLMBadRequestError(LLMError):
    """The provider rejected the request itself. Never retried."""

    code = AiErrorCode.llm_bad_request


class LLMConfigError(LLMError):
    """Missing or invalid configuration, a rejected key, an unknown model. Never retried."""

    code = AiErrorCode.llm_config


TRANSIENT_ERRORS: tuple[type[LLMError], ...] = (LLMTimeoutError, LLMRateLimitError, LLMUnavailableError)
"""Errors the runner retries up to ``LLM_MAX_RETRIES`` times, with backoff."""
