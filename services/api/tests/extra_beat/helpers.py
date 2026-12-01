"""Builders for the A7a3 tests: play a request to `awaiting_extra`, call the seller and buyer endpoints, read rows."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any

import pytest
from boto3.dynamodb.conditions import Key

from app import db, pipeline
from app.ai_client import FakeAiClient
from app.schemas.generated import VerdictLabel
from tests.capture.helpers import (
    Started,
    buyer_call,
    cookie_of,
    get_session,
    make_shop,
    many_lines,
    next_beat,
    play,
    play_all,
    put_frames,
    request_row,
    session_row,
    start,
    submit,
)
from tests.events import json_body
from tests.fake_clock import FakeClock
from tests.pipeline.helpers import Probe, pipeline_event, steer
from tests.seller_helpers import call

NEED = (VerdictLabel.need_more_evidence, 55)
FAKE = (VerdictLabel.suspected_fake, 20)
TRUSTED = (VerdictLabel.trusted, 92)

__all__ = [
    "FAKE",
    "NEED",
    "TRUSTED",
    "Awaiting",
    "Probe",
    "SerialTransactions",
    "Started",
    "actions",
    "advance_to",
    "buyer_call",
    "cookie_of",
    "deadline_of",
    "decide",
    "detail",
    "first_round",
    "get_session",
    "make_shop",
    "many_lines",
    "next_beat",
    "play",
    "play_all",
    "put_frames",
    "reopen",
    "request_row",
    "run_pipeline",
    "seller_list",
    "session_row",
    "start",
    "submit",
    "to_awaiting",
]


def run_pipeline(started: Started, *, reassess: Sequence[str] | None = None) -> str:
    event: dict[str, Any] = dict(pipeline_event(started))
    if reassess is not None:
        event["reassess_item_ids"] = list(reassess)
    return pipeline.handler(event, None)["result"]


class Awaiting:
    """A request played up to the invitation. `labels` is the steering map of `assess`: change it before the next run
    of the pipeline to change what the reassessment answers."""

    def __init__(self, started: Started, labels: dict[str, tuple[VerdictLabel, int]], probe: Probe) -> None:
        self.started = started
        self.labels = labels
        self.probe = probe


def to_awaiting(
    monkeypatch: pytest.MonkeyPatch,
    fake_ai: FakeAiClient,
    names: Sequence[str] = ("Coc su",),
    *,
    needs: Sequence[str] = ("i1",),
    others: Mapping[str, tuple[VerdictLabel, int]] | None = None,
    quantities: Sequence[int] | None = None,
    before_pipeline: Callable[[Started], None] | None = None,
) -> Awaiting:
    """Send a request for every line, play every beat (all pass), steer the first round so that the lines in `needs`
    are `need_more_evidence` (`others` gives the label of the rest), run the pipeline. The request is
    `awaiting_extra` when it returns."""
    awaiting, result = first_round(
        monkeypatch,
        fake_ai,
        names,
        needs=needs,
        others=others,
        quantities=quantities,
        before_pipeline=before_pipeline,
    )
    assert result == "awaiting_extra"
    return awaiting


def first_round(
    monkeypatch: pytest.MonkeyPatch,
    fake_ai: FakeAiClient,
    names: Sequence[str] = ("Coc su",),
    *,
    needs: Sequence[str] = ("i1",),
    others: Mapping[str, tuple[VerdictLabel, int]] | None = None,
    quantities: Sequence[int] | None = None,
    before_pipeline: Callable[[Started], None] | None = None,
) -> tuple[Awaiting, str]:
    """`to_awaiting` without the assertion: also returns what the pipeline answered. `before_pipeline` runs after the
    last beat and before the pipeline (to move the clock or change a limit)."""
    started = start(make_shop(names, quantities=quantities))
    play_all(started)
    labels: dict[str, tuple[VerdictLabel, int]] = {item_id: NEED for item_id in needs}
    labels.update(others or {})
    probe = steer(fake_ai, monkeypatch, labels=labels)
    if before_pipeline is not None:
        before_pipeline(started)
    return Awaiting(started, labels, probe), run_pipeline(started)


# ------------------------------------------------------------------------------------------------- the seller


def detail(started: Started) -> dict[str, Any]:
    response = call("GET", f"/api/seller/requests/{started.request_id}", cookie=started.shop.seller.cookie)
    assert response["statusCode"] == 200, response["body"]
    body: dict[str, Any] = json_body(response)
    return body


def seller_list(started: Started, **query: str) -> dict[str, Any]:
    response = call("GET", "/api/seller/requests", cookie=started.shop.seller.cookie, query=query or None)
    assert response["statusCode"] == 200, response["body"]
    body: dict[str, Any] = json_body(response)
    return body


def decide(started: Started, item_id: str = "i1", decision: str = "refund") -> dict[str, Any]:
    return call(
        "POST",
        f"/api/seller/requests/{started.request_id}/decision",
        body={"items": [{"item_id": item_id, "decision": decision, "note": None}]},
        cookie=started.shop.seller.cookie,
    )


def reopen(started: Started) -> dict[str, Any]:
    return call("POST", f"/api/seller/requests/{started.request_id}/reopen", cookie=started.shop.seller.cookie)


# ------------------------------------------------------------------------------------------------- the rows


def actions(started: Started) -> list[str]:
    """The `action` of every audit line of the request, oldest first."""
    page = db.table("audit_log").query(KeyConditionExpression=Key("request_id").eq(started.request_id))
    return [str(entry["action"]) for entry in page["Items"]]


def deadline_of(started: Started) -> datetime:
    return datetime.fromisoformat(str(session_row(started)["extra_deadline_at"]))


def advance_to(clock: FakeClock, moment: datetime, *, seconds_before: float = 0.0) -> None:
    """Move the fake clock to `moment` minus `seconds_before`."""
    clock.advance((moment - clock.now()).total_seconds() - seconds_before)


class SerialTransactions:
    """A DynamoDB client whose `transact_write_items` waits for the rival thread, then runs one at a time. Real
    DynamoDB runs transactions on one item one after the other; moto restores a snapshot when one is cancelled and so
    erases a concurrent one. The barrier keeps the race (both threads have read before either writes), the lock keeps
    moto sane (the same device as the C2d and Q01 tests). Only the first transaction of each thread waits at the
    barrier: a retry after a cancelled transaction has no rival left to wait for, and goes straight to the lock.
    `delay_here` makes the current thread sleep after its first barrier, so a test can pick who wins the lock."""

    def __init__(self, client: Any, parties: int) -> None:
        self._client = client
        self._barrier = threading.Barrier(parties)
        self._lock = threading.Lock()
        self._thread = threading.local()

    def delay_here(self, seconds: float) -> None:
        self._thread.delay = seconds

    def transact_write_items(self, **kwargs: Any) -> Any:
        if not getattr(self._thread, "passed", False):
            self._thread.passed = True
            self._barrier.wait(timeout=30)
            time.sleep(getattr(self._thread, "delay", 0.0))
        with self._lock:
            return self._client.transact_write_items(**kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)
