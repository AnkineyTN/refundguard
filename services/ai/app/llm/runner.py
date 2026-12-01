"""LLMRunner: validation, retries and cost, on top of any provider adapter (docs/contracts/llm.md section 2).

Per ``run`` call, every attempt produces one ``LlmUsage`` row, failed attempts included, so the caller
can add up the cost even when the call as a whole fails. The logs carry the task, tier, model, token
counts, latency and error code of each attempt, never the prompt, the complaint, an image or an answer.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from app.llm.base import LLMClient
from app.llm.config import DEFAULT_TIER_BY_TASK, LLMSettings
from app.llm.errors import TRANSIENT_ERRORS, LLMBadOutputError, LLMError, LLMRateLimitError
from app.llm.pricing import PriceTable
from app.llm.types import ImageInput, LLMCall
from app.schemas.generated import AiErrorCode, LlmTask, LlmTier, LlmUsage

logger = logging.getLogger(__name__)

MAX_WAIT_S = 8.0
BACKOFF_BASE_S = 0.5
MAX_JITTER_S = 0.25
BAD_OUTPUT_RETRIES = 1
MAX_CORRECTION_ERROR_CHARS = 300


@dataclass(frozen=True)
class LLMResult[T: BaseModel]:
    output: T
    """The validated Pydantic model."""
    usages: list[LlmUsage]
    """One row per attempt, failed ones included."""
    model: str
    """The model that answered the successful attempt."""


class LLMRunner:
    def __init__(
        self,
        client: LLMClient,
        settings: LLMSettings,
        prices: PriceTable | None = None,
        *,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
        jitter: Callable[[], float] | None = None,
    ) -> None:
        """``sleep``, ``clock`` and ``jitter`` can be replaced so tests never wait.

        By default they call ``time.sleep``, ``time.monotonic`` and ``random.uniform`` at the moment of use,
        so patching those functions works too. Raises ``LLMConfigError`` when a configured model has no price.
        """
        self._client = client
        self._settings = settings
        self._prices = prices if prices is not None else PriceTable.default()
        self._sleep = sleep if sleep is not None else _sleep_now
        self._clock = clock if clock is not None else _clock_now
        self._jitter = jitter if jitter is not None else _default_jitter
        self._prices.price(settings.fast_model)
        self._prices.price(settings.strong_model)

    @property
    def client(self) -> LLMClient:
        return self._client

    @property
    def settings(self) -> LLMSettings:
        return self._settings

    @property
    def prices(self) -> PriceTable:
        return self._prices

    def build_call(
        self,
        *,
        task: LlmTask,
        output_model: type[BaseModel],
        system: str,
        user_text: str,
        images: Sequence[ImageInput] = (),
        tier: LlmTier | None = None,
    ) -> LLMCall:
        """The call ``run`` makes first: tier, model, token limit and timeout resolved from the settings."""
        chosen = tier if tier is not None else DEFAULT_TIER_BY_TASK[task]
        return LLMCall(
            task=task,
            tier=chosen,
            model=self._settings.model_for(chosen),
            system=system,
            user_text=user_text,
            images=tuple(images),
            json_schema=output_model.model_json_schema(),
            max_output_tokens=self._settings.max_tokens_for(task),
            timeout_s=self._settings.timeout_for(chosen),
        )

    def run[T: BaseModel](
        self,
        *,
        task: LlmTask,
        output_model: type[T],
        system: str,
        user_text: str,
        images: Sequence[ImageInput] = (),
        tier: LlmTier | None = None,
    ) -> LLMResult[T]:
        """Call the model until the answer validates against ``output_model``, or raise an ``LLMError``.

        Transient errors (timeout, 429, 5xx) are retried up to ``LLM_MAX_RETRIES`` times with backoff
        (once at most for the ``assistant`` task).
        An answer that is not valid JSON or does not fit ``output_model`` is retried once, with a note
        about what was wrong. Refusals, bad requests and configuration errors are never retried.
        The raised error carries the usage of every attempt.
        """
        call = self.build_call(
            task=task, output_model=output_model, system=system, user_text=user_text, images=images, tier=tier
        )
        usages: list[LlmUsage] = []
        transient_retries = 0
        max_retries = self._settings.max_retries_for(task)
        bad_output_retries = 0
        while True:
            attempt = len(usages) + 1
            started = self._clock()
            try:
                raw = self._client.complete_json(call)
            except LLMError as error:
                latency_ms = self._elapsed_ms(started)
                served_model = error.served_model or call.model
                usages.append(
                    self._usage(
                        call,
                        attempt,
                        served_model,
                        error.input_tokens,
                        error.output_tokens,
                        latency_ms,
                        ok=False,
                        error_code=error.code,
                    )
                )
                if isinstance(error, LLMBadOutputError) and bad_output_retries < BAD_OUTPUT_RETRIES:
                    bad_output_retries += 1
                    call = _with_correction(call, error.message)
                    continue
                if isinstance(error, TRANSIENT_ERRORS) and transient_retries < max_retries:
                    retry_after = error.retry_after_s if isinstance(error, LLMRateLimitError) else None
                    self._sleep(self._delay(transient_retries, retry_after))
                    transient_retries += 1
                    continue
                error.usages = usages
                raise

            latency_ms = self._elapsed_ms(started)
            try:
                output = output_model.model_validate(json.loads(raw.text))
            except (ValueError, RecursionError) as problem:  # includes JSONDecodeError and pydantic's ValidationError
                usages.append(
                    self._usage(
                        call,
                        attempt,
                        raw.model,
                        raw.input_tokens,
                        raw.output_tokens,
                        latency_ms,
                        ok=False,
                        error_code=AiErrorCode.llm_bad_output,
                    )
                )
                reason = _describe_problem(problem)
                if bad_output_retries < BAD_OUTPUT_RETRIES:
                    bad_output_retries += 1
                    call = _with_correction(call, reason)
                    continue
                raise LLMBadOutputError(
                    f"the model's answer is not valid after {len(usages)} attempts: {reason}", usages=usages
                ) from problem

            usages.append(
                self._usage(
                    call, attempt, raw.model, raw.input_tokens, raw.output_tokens, latency_ms, ok=True, error_code=None
                )
            )
            return LLMResult(output=output, usages=usages, model=raw.model)

    def _elapsed_ms(self, started: float) -> int:
        return max(0, round((self._clock() - started) * 1000))

    def _delay(self, retry_index: int, retry_after_s: float | None) -> float:
        """Seconds to wait before retry number ``retry_index`` (0 for the first retry)."""
        if retry_after_s is not None:
            return min(MAX_WAIT_S, max(0.0, retry_after_s))
        backoff = min(MAX_WAIT_S, BACKOFF_BASE_S * (1 << min(retry_index, 10)))
        return backoff + min(MAX_JITTER_S, max(0.0, self._jitter()))

    def _usage(
        self,
        call: LLMCall,
        attempt: int,
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
        *,
        ok: bool,
        error_code: AiErrorCode | None,
    ) -> LlmUsage:
        model = (model or call.model)[:100]
        cost = self._prices.cost_usd_micros(model, input_tokens, output_tokens)
        usage = LlmUsage(
            task=call.task,
            tier=call.tier,
            provider=self._client.provider,
            model=model,
            attempt=attempt,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd_micros=cost,
            ok=ok,
            error_code=error_code,
        )
        logger.info(
            "llm_attempt task=%s tier=%s model=%s attempt=%d ok=%s error_code=%s "
            "input_tokens=%d output_tokens=%d latency_ms=%d cost_usd_micros=%d",
            usage.task.value,
            usage.tier.value,
            usage.model,
            usage.attempt,
            usage.ok,
            usage.error_code.value if usage.error_code else "none",
            usage.input_tokens,
            usage.output_tokens,
            usage.latency_ms,
            usage.cost_usd_micros,
        )
        return usage


def _sleep_now(seconds: float) -> None:
    time.sleep(seconds)


def _clock_now() -> float:
    return time.monotonic()


def _default_jitter() -> float:
    return random.uniform(0.0, MAX_JITTER_S)


def _with_correction(call: LLMCall, reason: str) -> LLMCall:
    """The same call with a note about the first problem of the previous answer appended to the user text."""
    note = (
        "Your previous answer did not match the required JSON schema: "
        f"{reason[:MAX_CORRECTION_ERROR_CHARS]}. Answer again with JSON only."
    )
    return dataclasses.replace(call, user_text=f"{call.user_text}\n\n{note}")


def _describe_problem(problem: Exception) -> str:
    """The first problem with the answer, without echoing any of the model's text (Pydantic errors quote it)."""
    if isinstance(problem, json.JSONDecodeError):
        return f"invalid JSON ({problem.msg} at line {problem.lineno} column {problem.colno})"
    if isinstance(problem, ValidationError):
        first = problem.errors(include_input=False, include_url=False)[0]
        location = ".".join(str(part) for part in first["loc"]) or "(root)"
        return f"{location}: {first['msg']}"
    return "the answer could not be read as JSON"
