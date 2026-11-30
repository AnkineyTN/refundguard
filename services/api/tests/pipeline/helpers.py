"""Builders for the C3b tests: play a request to the end, steer what `assess` answers, read the rows back."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

from app import db
from app.ai_client import FakeAiClient
from app.schemas.generated import AiAssessRequest, AiErrorResponse, Verdict, VerdictLabel
from tests.capture.helpers import Shop, Started, make_shop, play_all, session_row, start

CHEAP_SOFT_CAP = "0.000001"


@dataclass
class Probe:
    """What a steered `assess` saw: the most calls that ran at the same time, and the requests in call order."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    running: int = 0
    peak: int = 0
    order: list[str] = field(default_factory=list)


def steer(
    fake_ai: FakeAiClient,
    monkeypatch: pytest.MonkeyPatch,
    *,
    labels: Mapping[str, tuple[VerdictLabel, int]] | None = None,
    delay_s: float = 0.0,
    before: Callable[[AiAssessRequest], None] | None = None,
) -> Probe:
    """Wrap `fake_ai.assess`: wait `delay_s`, run `before(request)`, then answer with the label and score chosen for
    the unit in `labels` (the fake answers a trusted verdict for everything). Counts the calls running together."""
    original = fake_ai.assess
    probe = Probe()

    def assess(request: AiAssessRequest) -> Verdict | AiErrorResponse:
        with probe.lock:
            probe.running += 1
            probe.peak = max(probe.peak, probe.running)
            probe.order.append(request.input.item_id)
        try:
            if before is not None:
                before(request)
            if delay_s:
                time.sleep(delay_s)
            answer = original(request)
            if isinstance(answer, Verdict) and labels and request.input.item_id in labels:
                label, score = labels[request.input.item_id]
                answer = answer.model_copy(update={"label": label, "trust_score": score})
            return answer
        finally:
            with probe.lock:
                probe.running -= 1

    monkeypatch.setattr(fake_ai, "assess", assess)
    return probe


def played(names: Sequence[str]) -> Started:
    """A request for every line of a new shop, with every beat played and passed. The request is `assessing`."""
    started = start(make_shop(names))
    play_all(started)
    return started


def request_row(started: Started) -> dict[str, Any]:
    row = db.get_item("requests", {"shop_id": started.shop.shop_id, "request_id": started.request_id})
    assert row is not None
    return row


def set_status(started: Started, status: str) -> None:
    db.table("requests").update_item(
        Key={"shop_id": started.shop.shop_id, "request_id": started.request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": status},
    )


def closeup_key(started: Started, item_id: str) -> str:
    """The best frame of the closeup of a unit, read from the session the way the contract describes it."""
    session = session_row(started)
    for planned, state in zip(session["challenge"]["beats"], session["beats"], strict=True):
        if planned["role"] == "closeup" and planned["item_ids"] == [item_id]:
            attempt = next(a for a in state["attempts"] if a["outcome"] == "pass")
            return str(attempt["frame_keys"][attempt["best_frame_index"]])
    raise AssertionError(f"no closeup beat for {item_id}")


def requests_by_item(fake_ai: FakeAiClient) -> dict[str, AiAssessRequest]:
    return {request.input.item_id: request for request in fake_ai.requests["assess"]}


def pipeline_event(started: Started) -> dict[str, str]:
    return {"shop_id": started.shop.shop_id, "request_id": started.request_id}


__all__ = [
    "CHEAP_SOFT_CAP",
    "Probe",
    "Shop",
    "closeup_key",
    "pipeline_event",
    "played",
    "request_row",
    "requests_by_item",
    "set_status",
    "steer",
]
