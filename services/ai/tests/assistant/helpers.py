"""Shared by the assistant tests: the documented example, scripted runners and the contract checks."""

from __future__ import annotations

from typing import Any

from app.llm.fake import FakeJSON, FakeLLMClient, FakeReply, fake_runner
from app.llm.runner import LLMRunner
from tests.entrypoint.helpers import example

ULID_CITED = "01KB35R2M8X4C6V9B1N3P5Q7S9"
ULID_OTHER = "01KB35R2M8X4C6V9B1N3P5Q7SA"


def request() -> dict[str, Any]:
    """The documented second-round request: one tool call already ran, ``rounds_left`` 3."""
    return example("ai_assistant_request.docs")


def tools_output() -> dict[str, Any]:
    """What the model returns to ask for tools: the example step without the parts code adds."""
    step = example("assistant_step.tools")
    return {key: step[key] for key in ("kind", "calls", "answer_vi", "cited_request_ids", "drafts")}


def answer_output(**changes: Any) -> dict[str, Any]:
    step = example("assistant_step.answer")
    output = {key: step[key] for key in ("kind", "calls", "answer_vi", "cited_request_ids", "drafts")}
    output.update(changes)
    return output


def runner_with(*replies: FakeReply, **settings: Any) -> tuple[LLMRunner, FakeLLMClient]:
    client = FakeLLMClient(script={"assistant": list(replies)})
    if settings:
        from app.llm.config import FAKE_FAST_MODEL, FAKE_STRONG_MODEL, LLMSettings

        return fake_runner(
            client, settings=LLMSettings(fast_model=FAKE_FAST_MODEL, strong_model=FAKE_STRONG_MODEL, **settings)
        ), client
    return fake_runner(client), client


def json_reply(data: dict[str, Any]) -> FakeJSON:
    return FakeJSON(data)
