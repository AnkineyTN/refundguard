"""Shared helpers for the LLM layer tests. Nothing here touches the network."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.llm.config import LLMSettings
from app.llm.errors import LLMError
from app.llm.pricing import PriceTable
from app.llm.runner import LLMRunner
from app.llm.types import LLMCall, RawLLMResponse
from app.schemas.generated import LlmProvider

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"


class Answer(BaseModel):
    """Output model used by the runner tests."""

    hand_visible: bool
    finger_count: int = Field(ge=0, le=5)
    image_quality: Literal["clear", "blurry"]


GOOD: dict[str, Any] = {"hand_visible": True, "finger_count": 3, "image_quality": "clear"}


class Sleeper:
    """Replaces time.sleep: records the requested delays and never waits."""

    def __init__(self) -> None:
        self.sleeps: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.sleeps.append(seconds)


class StepClock:
    """Monotonic clock stub: every reading advances time by ``step`` seconds."""

    def __init__(self, step: float = 0.25) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value


class ScriptedClient:
    """LLMClient whose steps are RawLLMResponse values to return or exceptions to raise."""

    provider: LlmProvider = LlmProvider.fake

    def __init__(self, steps: Sequence[RawLLMResponse | Exception]) -> None:
        self.steps = list(steps)
        self.calls: list[LLMCall] = []

    def complete_json(self, call: LLMCall) -> RawLLMResponse:
        self.calls.append(call)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def raw(
    data: str | dict[str, Any],
    *,
    input_tokens: int = 100,
    output_tokens: int = 20,
    model: str = HAIKU,
) -> RawLLMResponse:
    text = data if isinstance(data, str) else json.dumps(data)
    return RawLLMResponse(text=text, input_tokens=input_tokens, output_tokens=output_tokens, model=model)


def build_runner(
    client: Any,
    *,
    jitter: float = 0.0,
    clock: Callable[[], float] | None = None,
    prices: PriceTable | None = None,
    **settings: Any,
) -> tuple[LLMRunner, Sleeper]:
    """Runner wired with a recording sleeper, a fixed jitter and Haiku/Sonnet as the two models."""
    sleeper = Sleeper()
    config = LLMSettings(fast_model=HAIKU, strong_model=SONNET, **settings)
    runner = LLMRunner(client, config, prices, sleep=sleeper, clock=clock or StepClock(), jitter=lambda: jitter)
    return runner, sleeper


def usage_codes(error: LLMError) -> list[str | None]:
    return [None if u.error_code is None else u.error_code.value for u in error.usages]
