"""FakeLLMClient: the provider used by every test (docs/contracts/llm.md section 4, ``fake``).

A script says what the fake answers for each task, one reply per call, in order. When a task's script
runs out, the fixture for that task answers; with no fixture the call fails with ``LLMConfigError``.
Every ``LLMCall`` is appended to ``calls`` so tests can inspect the prompt, the images, the tier and the model.
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.llm.config import FAKE_FAST_MODEL, FAKE_STRONG_MODEL, LLMSettings
from app.llm.errors import (
    LLMConfigError,
    LLMRateLimitError,
    LLMRefusedError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.llm.pricing import PriceTable
from app.llm.runner import LLMRunner
from app.llm.types import LLMCall, RawLLMResponse
from app.schemas.generated import LlmProvider, LlmTask


@dataclass(frozen=True)
class FakeJSON:
    """A valid answer. ``data`` is anything JSON-serialisable, or a Pydantic model."""

    data: Any
    input_tokens: int = 100
    output_tokens: int = 20


@dataclass(frozen=True)
class FakeBadJSON:
    """An answer that is not what was asked for (by default not even JSON)."""

    text: str = "{not json"
    input_tokens: int = 100
    output_tokens: int = 20


@dataclass(frozen=True)
class FakeTimeout:
    """The call ran out of time."""


@dataclass(frozen=True)
class FakeRateLimited:
    """HTTP 429, optionally with a retry-after hint in seconds."""

    retry_after_s: float | None = None


@dataclass(frozen=True)
class FakeUnavailable:
    """A 5xx or a lost connection."""


@dataclass(frozen=True)
class FakeRefused:
    """The model refused. The tokens, if any, were still billed."""

    input_tokens: int = 0
    output_tokens: int = 0


FakeReply = FakeJSON | FakeBadJSON | FakeTimeout | FakeRateLimited | FakeUnavailable | FakeRefused


class FakeLLMClient:
    provider: LlmProvider = LlmProvider.fake

    def __init__(
        self,
        script: Mapping[LlmTask, Sequence[FakeReply]] | Mapping[str, Sequence[FakeReply]] | None = None,
        fixtures: Mapping[LlmTask, Any] | Mapping[str, Any] | None = None,
        served_model: str | None = None,
    ) -> None:
        """``script`` and ``fixtures`` are keyed by task (``LlmTask`` or its string value).

        ``served_model`` is reported as the model that answered, to imitate an API fallback.
        By default the fake reports the model it was asked for.
        """
        self._script: dict[LlmTask, deque[FakeReply]] = {
            LlmTask(task): deque(replies) for task, replies in (script or {}).items()
        }
        self._fixtures: dict[LlmTask, Any] = {LlmTask(task): data for task, data in (fixtures or {}).items()}
        self.served_model = served_model
        self.calls: list[LLMCall] = []

    @classmethod
    def from_fixture_dir(
        cls,
        path: str | Path,
        *,
        script: Mapping[LlmTask, Sequence[FakeReply]] | Mapping[str, Sequence[FakeReply]] | None = None,
        served_model: str | None = None,
    ) -> FakeLLMClient:
        """Fixtures from the files ``<task>.json`` (``classify.json``, ``check_beat.json``, ``assess.json``)."""
        directory = Path(path)
        if not directory.is_dir():
            raise LLMConfigError(f"fixture directory does not exist: {directory}")
        fixtures: dict[LlmTask, Any] = {}
        for task in LlmTask:
            file = directory / f"{task.value}.json"
            if not file.is_file():
                continue
            try:
                fixtures[task] = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise LLMConfigError(f"cannot read fixture {file.name}: {error}") from error
        return cls(script=script, fixtures=fixtures, served_model=served_model)

    def complete_json(self, call: LLMCall) -> RawLLMResponse:
        self.calls.append(call)
        replies = self._script.get(call.task)
        if replies:
            reply = replies.popleft()
        elif call.task in self._fixtures:
            reply = FakeJSON(self._fixtures[call.task])
        else:
            raise LLMConfigError(f"the fake has no script left and no fixture for task {call.task.value!r}")
        model = self.served_model or call.model
        if isinstance(reply, FakeJSON):
            return RawLLMResponse(_dump(reply.data), reply.input_tokens, reply.output_tokens, model)
        if isinstance(reply, FakeBadJSON):
            return RawLLMResponse(reply.text, reply.input_tokens, reply.output_tokens, model)
        if isinstance(reply, FakeTimeout):
            raise LLMTimeoutError("fake timeout")
        if isinstance(reply, FakeRateLimited):
            raise LLMRateLimitError("fake rate limit", retry_after_s=reply.retry_after_s)
        if isinstance(reply, FakeUnavailable):
            raise LLMUnavailableError("fake server error")
        raise LLMRefusedError(
            "fake refusal", input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, served_model=model
        )


def _dump(data: Any) -> str:
    if isinstance(data, BaseModel):
        return data.model_dump_json()
    return json.dumps(data, ensure_ascii=False)


def _no_sleep(_seconds: float) -> None:
    return None


def fake_runner(
    client: FakeLLMClient | None = None,
    *,
    settings: LLMSettings | None = None,
    prices: PriceTable | None = None,
    sleep: Callable[[float], None] | None = None,
) -> LLMRunner:
    """A runner over a fake client with the free ``fake-fast`` / ``fake-strong`` models, for tests.

    It never waits: the default ``sleep`` does nothing, so retry backoff costs no time.
    """
    return LLMRunner(
        client if client is not None else FakeLLMClient(),
        settings if settings is not None else LLMSettings(fast_model=FAKE_FAST_MODEL, strong_model=FAKE_STRONG_MODEL),
        prices,
        sleep=sleep if sleep is not None else _no_sleep,
    )
