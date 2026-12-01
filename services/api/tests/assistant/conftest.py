"""Fixtures and builders of the assistant tests (B6a3): moto, the fake AI function with a script, a clock a test moves.

Every test runs offline: the AI function is `FakeAiClient` (`AI_RUNTIME=fake`) and the loop's clock is a number the
test sets (`loop_clock`), so nothing waits for 18 or 24 seconds.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator
from typing import Any, cast

import pytest

from app import ai_client, assistant, db
from app.ai_client import FakeAiClient
from app.config import get_settings
from app.schemas.generated import (
    AiAssistantRequest,
    AiErrorResponse,
    AssistantStep,
    AssistantTool,
    AssistantToolCall,
    RequestStatus,
)
from tests import contract_schema
from tests.events import json_body
from tests.inbox.conftest import Built, Line, build_request
from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, call, make_seller

ENDPOINT = "/api/seller/assistant"
_TOOLS_EXAMPLE: dict[str, Any] = json.loads(
    (contract_schema.EXAMPLES / "valid" / "assistant_step.tools.json").read_text(encoding="utf-8")
)
_USAGE: dict[str, Any] = _TOOLS_EXAMPLE["llm_usage"][0]


@pytest.fixture(autouse=True)
def _fresh_ai_client() -> Iterator[None]:
    ai_client.reset_cache()
    yield
    ai_client.reset_cache()


@pytest.fixture(autouse=True)
def _tables_and_clock(tables: list[str], session_key: bytes, media_bucket: str, fake_clock: object) -> None:
    """Every test of this folder has moto's tables, the bucket, the signing key and the frozen clock."""


@pytest.fixture
def fake_ai() -> FakeAiClient:
    return cast(FakeAiClient, ai_client.get_ai_client(get_settings()))


@pytest.fixture
def seller() -> Seller:
    return make_seller()


@pytest.fixture
def other_seller() -> Seller:
    return make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")


class LoopClock:
    """The monotonic clock of the assistant loop. `t` is the seconds since the request arrived."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def loop_clock(monkeypatch: pytest.MonkeyPatch) -> LoopClock:
    clock = LoopClock()
    monkeypatch.setattr(assistant, "_monotonic", clock)
    return clock


# ---------------------------------------------------------------------------------------- scripted steps


def tool_call(tool: AssistantTool, **arguments: Any) -> AssistantToolCall:
    """A flat call; the arguments the tool does not use are null."""
    values: dict[str, Any] = {"request_id": None, "label": None, "status": None, "order_code": None, "days": None}
    values.update(arguments)
    return AssistantToolCall(tool=tool, **values)


def list_call(**arguments: Any) -> AssistantToolCall:
    return tool_call(AssistantTool.list_requests, **arguments)


def get_call(request_id: str | None) -> AssistantToolCall:
    return tool_call(AssistantTool.get_request, request_id=request_id)


def stats_call(days: int | None = None) -> AssistantToolCall:
    return tool_call(AssistantTool.get_stats, days=days)


def usage(cost_micros: int = 190, **changes: Any) -> list[dict[str, Any]]:
    entry = copy.deepcopy(_USAGE)
    entry["cost_usd_micros"] = cost_micros
    entry.update(changes)
    return [entry]


def tools_step(*calls: AssistantToolCall, cost_micros: int = 190) -> AssistantStep:
    return AssistantStep.model_validate(
        {
            "schema_version": "1.0",
            "kind": "tools",
            "calls": [item.model_dump(mode="json") for item in calls],
            "answer_vi": None,
            "cited_request_ids": [],
            "drafts": [],
            "llm_usage": usage(cost_micros),
        }
    )


def answer_step(
    text: str = "Đã xem.",
    cited: list[str] | None = None,
    drafts: list[tuple[str, str, str]] | None = None,
    cost_micros: int = 190,
) -> AssistantStep:
    """An answer; `drafts` are `(request_id, item_id, decision)`."""
    return AssistantStep.model_validate(
        {
            "schema_version": "1.0",
            "kind": "answer",
            "calls": [],
            "answer_vi": text,
            "cited_request_ids": cited or [],
            "drafts": [
                {"request_id": request_id, "item_id": item_id, "decision": decision}
                for request_id, item_id, decision in drafts or []
            ],
            "llm_usage": usage(cost_micros),
        }
    )


def error_response(code: str = "llm_unavailable", cost_micros: int = 90) -> AiErrorResponse:
    return AiErrorResponse.model_validate(
        {
            "schema_version": "1.0",
            "error": {"code": code, "message": "The model could not be reached.", "llm_usage": usage(cost_micros)},
        }
    )


def script(fake_ai: FakeAiClient, *entries: AssistantStep | AiErrorResponse | Exception | Callable[..., Any]) -> None:
    fake_ai.assistant_script.extend(entries)


def last_request(fake_ai: FakeAiClient) -> AiAssistantRequest:
    return cast(AiAssistantRequest, fake_ai.requests["assistant"][-1])


# ------------------------------------------------------------------------------------------------ the call


def ask(
    seller: Seller | None,
    message: str = "Hồ sơ nào cần xem trước?",
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    body = {"message": message, "history": history or []}
    return call("POST", ENDPOINT, body=body, cookie=None if seller is None else seller.cookie)


def ok(response: dict[str, Any]) -> dict[str, Any]:
    assert response["statusCode"] == 200, response["body"]
    reply: dict[str, Any] = json_body(response)
    contract_schema.assert_matches_schema("assistant_reply", reply)
    return reply


def counter(kind: str, scope: str, now_s: int) -> int:
    from app import rate_limit

    return rate_limit.used(kind, scope, now_s)


# ------------------------------------------------------------------------------------------------ the data


def request_with(
    seller: Seller,
    *,
    label: str = "suspected_fake",
    score: int = 22,
    complaint: str | None = None,
    decision_note: str | None = None,
    explanation: str | None = None,
    status: str = RequestStatus.ready.value,
    order_code: str | None = None,
    group: str = "physical_damage",
) -> Built:
    """One request of one line with a stored verdict. The texts of the three free fields can be set."""
    line = Line(
        group=group,
        label=None if group == "not_verifiable" else label,
        score=None if group == "not_verifiable" else score,
        verdict=group != "not_verifiable",
    )
    built = build_request(seller, lines=[line], status=status, order_code=order_code)
    row = db.get_item("requests", {"shop_id": seller.shop_id, "request_id": built.request_id})
    assert row is not None
    item = row["items"][0]
    if complaint is not None:
        item["complaint_text"] = complaint
    if decision_note is not None:
        item["decision"] = {"decision": "reject", "note": decision_note, "decided_at": "2026-11-29T08:50:00.000Z"}
    if explanation is not None:
        for signal in item["verdict"]["signals"]:
            signal["explanation_vi"] = explanation
    db.table("requests").put_item(Item=row)
    return built
