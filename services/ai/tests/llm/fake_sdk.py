"""A stand-in for ``anthropic.Anthropic`` that records requests and never touches the network.

Responses and errors are real SDK objects (``anthropic.types.Message``, ``anthropic.RateLimitError``...), so
the adapter is tested against the attribute names and class hierarchy of the installed SDK.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import anthropic
import httpx2
from anthropic.types import Message, TextBlock, ThinkingBlock, Usage
from anthropic.types.beta import BetaMessage, BetaTextBlock, BetaUsage

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")

# What the API sends back for a normal answer, as JSON.
OK_BODY: dict[str, Any] = {
    "id": "msg_wire",
    "type": "message",
    "role": "assistant",
    "model": "claude-haiku-5-5",
    "content": [{"type": "text", "text": '{"hand_visible": true, "finger_count": 3, "image_quality": "clear"}'}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 1500, "output_tokens": 200},
}


# Every variable the SDK reads when it builds a client (except ANTHROPIC_CUSTOM_HEADERS, which the adapter refuses and
# the isolation tests cover on its own), each with a value that must never show up in a request.
AMBIENT_SDK_ENVIRONMENT: dict[str, str] = {
    "ANTHROPIC_API_KEY": "AMBIENT-API-KEY-7781",
    "ANTHROPIC_AUTH_TOKEN": "AMBIENT-AUTH-TOKEN-7781",
    "ANTHROPIC_BASE_URL": "https://gateway.invalid",
    "ANTHROPIC_WEBHOOK_SIGNING_KEY": "AMBIENT-WEBHOOK-KEY-7781",
    "ANTHROPIC_PROFILE": "AMBIENT-PROFILE-7781",
    "ANTHROPIC_CONFIG_DIR": "AMBIENT-CONFIG-DIR-7781",
    "ANTHROPIC_IDENTITY_TOKEN": "AMBIENT-IDENTITY-TOKEN-7781",
    "ANTHROPIC_IDENTITY_TOKEN_FILE": "AMBIENT-IDENTITY-TOKEN-FILE-7781",
    "ANTHROPIC_FEDERATION_RULE_ID": "AMBIENT-RULE-7781",
    "ANTHROPIC_ORGANIZATION_ID": "AMBIENT-ORG-7781",
    "ANTHROPIC_SERVICE_ACCOUNT_ID": "AMBIENT-SERVICE-ACCOUNT-7781",
    "ANTHROPIC_WORKSPACE_ID": "AMBIENT-WORKSPACE-7781",
    "ANTHROPIC_SCOPE": "AMBIENT-SCOPE-7781",
    "ANTHROPIC_OPEN_TELEMETRY": "true",
    "ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE": "content",
    "ANTHROPIC_OPEN_TELEMETRY_PROPAGATION": "true",
}


def with_mock_transport(
    sdk: anthropic.Anthropic, handler: Callable[[httpx2.Request], httpx2.Response] | None = None
) -> tuple[anthropic.Anthropic, list[httpx2.Request]]:
    """A copy of ``sdk``, with its key, URL and options, whose HTTP layer is a mock that records every request.

    Without a ``handler`` it answers every request with ``OK_BODY``. Nothing leaves the process.
    """
    seen: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return handler(request) if handler is not None else httpx2.Response(200, json=OK_BODY)

    return sdk.copy(http_client=httpx2.Client(transport=httpx2.MockTransport(answer))), seen


def message(
    text: str | None = '{"hand_visible": true, "finger_count": 3, "image_quality": "clear"}',
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 1500,
    output_tokens: int = 200,
    model: str = "claude-haiku-5-5",
    thinking: bool = False,
    beta: bool = False,
) -> Any:
    """A real SDK response. ``text=None`` gives a response without any text block."""
    blocks: list[Any] = []
    if thinking:
        blocks.append(ThinkingBlock(type="thinking", thinking="let me think", signature="sig"))
    if text is not None:
        text_block = BetaTextBlock if beta else TextBlock
        blocks.append(text_block(type="text", text=text, citations=None))
    if beta:
        return BetaMessage(
            id="msg_test",
            content=blocks,
            model=model,
            role="assistant",
            stop_reason=stop_reason,
            stop_sequence=None,
            type="message",
            usage=BetaUsage(input_tokens=input_tokens, output_tokens=output_tokens),
        )
    return Message(
        id="msg_test",
        content=blocks,
        model=model,
        role="assistant",
        stop_reason=stop_reason,
        stop_sequence=None,
        type="message",
        usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def response(status: int, headers: dict[str, str] | None = None) -> httpx2.Response:
    return httpx2.Response(status, headers=headers or {}, request=REQUEST)


def status_error(
    cls: type[anthropic.APIStatusError],
    status: int,
    *,
    headers: dict[str, str] | None = None,
    message_text: str = "api says no",
    error_type: str = "invalid_request_error",
) -> anthropic.APIStatusError:
    body = {"type": "error", "error": {"type": error_type, "message": message_text}}
    return cls(f"Error code: {status} - {body}", response=response(status, headers), body=body)


@dataclass
class SDKCall:
    endpoint: str  # "messages.create" or "beta.messages.create"
    kwargs: dict[str, Any]
    options: dict[str, Any]  # what with_options() was given on the way to this call


@dataclass
class _Resource:
    sdk: FakeSDK
    endpoint: str
    options: dict[str, Any] | None

    def create(self, **kwargs: Any) -> Any:
        if self.options is None:
            raise AssertionError("create() must be called on the client returned by with_options()")
        self.sdk.calls.append(SDKCall(self.endpoint, kwargs, dict(self.options)))
        outcome = self.sdk.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class _Beta:
    def __init__(self, sdk: FakeSDK, options: dict[str, Any] | None) -> None:
        self.messages = _Resource(sdk, "beta.messages.create", options)


@dataclass
class FakeSDK:
    """Quacks like ``anthropic.Anthropic`` for the two endpoints the adapter uses."""

    outcomes: list[Any]
    calls: list[SDKCall] = field(default_factory=list)
    scopes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def messages(self) -> _Resource:
        return _Resource(self, "messages.create", None)

    @property
    def beta(self) -> _Beta:
        return _Beta(self, None)

    def with_options(self, **options: Any) -> _Scoped:
        self.scopes.append(options)
        return _Scoped(self, options)


class _Scoped:
    def __init__(self, sdk: FakeSDK, options: dict[str, Any]) -> None:
        self.messages = _Resource(sdk, "messages.create", options)
        self.beta = _Beta(sdk, options)
