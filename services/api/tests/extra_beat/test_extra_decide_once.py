"""An item is decided once on the `awaiting_extra` path of endpoint 15 too (F5)."""

from __future__ import annotations

from typing import Any

import pytest

from app import db, inbox
from app.ai_client import FakeAiClient
from tests.capture.helpers import Started
from tests.events import error_code, json_body
from tests.extra_beat.helpers import decide, request_row, session_row, to_awaiting

pytestmark = pytest.mark.usefixtures("_moto")

ALREADY_VI = "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu."
EARLIER = {"decision": "refund", "note": "Quyết định trước.", "decided_at": "2026-12-03T01:00:00Z"}


def _decide_item_directly(started: Started, index: int) -> None:
    db.table("requests").update_item(
        Key={"shop_id": started.shop.seller.shop_id, "request_id": started.request_id},
        UpdateExpression="SET #it[" + str(index) + "].#d = :d",
        ExpressionAttributeNames={"#it": "items", "#d": "decision"},
        ExpressionAttributeValues={":d": EARLIER},
    )


def _nothing_written(started: Started) -> None:
    row = request_row(started)
    assert row["status"] == "awaiting_extra"
    assert session_row(started)["status"] == "extra_pending"
    assert row["items"][1].get("decision") is None
    assert [item["extra"]["status"] for item in row["items"]] == ["pending", "pending"]
    assert row.get("emails", []) == []


def test_extra_beat_a_decided_item_is_409_already_decided_and_the_phase_goes_on(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    _decide_item_directly(started, 0)

    answer = decide(started, "i1", "reject")

    assert answer["statusCode"] == 409
    assert error_code(answer) == "already_decided"
    assert json_body(answer)["error"]["message_vi"] == ALREADY_VI
    assert request_row(started)["items"][0]["decision"] == EARLIER
    assert request_row(started)["status"] == "awaiting_extra"
    assert session_row(started)["status"] == "extra_pending"


def test_extra_beat_a_body_with_a_decided_and_an_undecided_item_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    from tests.seller_helpers import call

    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    _decide_item_directly(started, 0)
    body = {
        "items": [
            {"item_id": "i2", "decision": "reject", "note": None},
            {"item_id": "i1", "decision": "reject", "note": None},
        ]
    }

    answer = call(
        "POST", f"/api/seller/requests/{started.request_id}/decision", body=body, cookie=started.shop.seller.cookie
    )

    assert answer["statusCode"] == 409 and error_code(answer) == "already_decided"
    _nothing_written(started)


def test_extra_beat_the_transaction_loses_the_race_to_another_decision_on_the_same_item(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    real_load = inbox._load
    loads = {"count": 0}

    def load_then_let_the_other_win(shop_id: str, request_id: str) -> dict[str, Any]:
        row = real_load(shop_id, request_id)
        loads["count"] += 1
        if loads["count"] == 1:
            _decide_item_directly(started, 0)
        return row

    monkeypatch.setattr(inbox, "_load", load_then_let_the_other_win)

    answer = decide(started, "i1", "reject")

    assert answer["statusCode"] == 409 and error_code(answer) == "already_decided"
    assert request_row(started)["items"][0]["decision"] == EARLIER
    assert request_row(started)["status"] == "awaiting_extra"
    assert session_row(started)["status"] == "extra_pending"


def test_extra_beat_an_undecided_item_is_still_decided_when_another_one_is_decided(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient
) -> None:
    aw = to_awaiting(monkeypatch, fake_ai, ("Coc su", "Dia su"), needs=("i1", "i2"))
    started = aw.started
    _decide_item_directly(started, 0)

    answer = decide(started, "i2", "reject")

    assert answer["statusCode"] == 200, answer["body"]
    row = request_row(started)
    assert row["items"][0]["decision"] == EARLIER
    assert row["items"][1]["decision"]["decision"] == "reject"
    assert row["status"] == "ready"
