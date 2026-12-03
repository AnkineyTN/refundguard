"""Endpoint 15: an item of a request is decided once (F5). A second decision on it is `409 already_decided`; the
seller who wants to start again reopens the request (16)."""

from __future__ import annotations

from typing import Any

import pytest

from app import db, inbox
from tests.events import error_code, json_body
from tests.inbox.conftest import Built, Line, build_request, request_row
from tests.inbox.test_decision import audit_rows, decide, entry, three_items
from tests.seller_helpers import Seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

ALREADY_VI = "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu."


def decisions_of(built: Built) -> list[Any]:
    return [item["decision"] for item in request_row(built.shop_id, built.request_id)["items"]]


def test_a_second_decision_on_the_same_item_is_409_already_decided_and_changes_nothing(seller: Seller) -> None:
    built = three_items(seller)
    assert decide(seller, built.request_id, [entry("i1", "refund", "Đồng ý.")])["statusCode"] == 200
    before = decisions_of(built)
    audit_before = audit_rows(built.request_id)

    response = decide(seller, built.request_id, [entry("i1", "reject", "Đổi ý.")])

    assert response["statusCode"] == 409
    assert error_code(response) == "already_decided"
    assert json_body(response)["error"]["message_vi"] == ALREADY_VI
    assert decisions_of(built) == before
    assert audit_rows(built.request_id) == audit_before


def test_a_decision_that_names_a_decided_and_an_undecided_item_writes_nothing(seller: Seller) -> None:
    built = three_items(seller)
    assert decide(seller, built.request_id, [entry("i1")])["statusCode"] == 200
    before = decisions_of(built)

    response = decide(seller, built.request_id, [entry("i2", "reject"), entry("i1", "reject")])

    assert response["statusCode"] == 409
    assert error_code(response) == "already_decided"
    assert decisions_of(built) == before
    assert before[1] is None  # i2 was not written either
    assert len(audit_rows(built.request_id)) == 1  # only the first call's line


def test_an_item_seeded_with_a_decision_is_already_decided(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True, decision="reject"), Line()])
    response = decide(seller, built.request_id, [entry("i1")])
    assert response["statusCode"] == 409
    assert error_code(response) == "already_decided"


def test_an_undecided_item_of_the_same_request_can_still_be_decided(seller: Seller) -> None:
    built = three_items(seller)
    assert decide(seller, built.request_id, [entry("i1")])["statusCode"] == 200
    assert decide(seller, built.request_id, [entry("i2", "request_more_evidence")])["statusCode"] == 200
    assert decide(seller, built.request_id, [entry("i3", "reject")])["statusCode"] == 200
    assert [(d or {}).get("decision") for d in decisions_of(built)] == ["refund", "request_more_evidence", "reject"]


def test_a_decided_request_more_evidence_item_is_also_locked_against_a_new_decision(seller: Seller) -> None:
    built = three_items(seller)
    assert decide(seller, built.request_id, [entry("i1", "request_more_evidence")])["statusCode"] == 200
    response = decide(seller, built.request_id, [entry("i1", "refund")])
    assert response["statusCode"] == 409 and error_code(response) == "already_decided"


def test_a_reopened_request_answers_invalid_state_not_already_decided(seller: Seller) -> None:
    built = three_items(seller)
    assert decide(seller, built.request_id, [entry("i1")])["statusCode"] == 200
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": "reopened"},
    )
    response = decide(seller, built.request_id, [entry("i1", "reject")])
    assert response["statusCode"] == 409 and error_code(response) == "invalid_state"


def test_the_write_loses_the_race_to_another_decision_on_the_same_item(
    seller: Seller, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both calls read the row with no decision on i1; the other call writes first. This call's condition fails, it
    reads the row again and answers `already_decided`, and the other decision stands."""
    built = three_items(seller)
    real_load = inbox._load
    calls = {"count": 0}

    def load_then_let_the_other_win(shop_id: str, request_id: str) -> dict[str, Any]:
        row = real_load(shop_id, request_id)
        calls["count"] += 1
        if calls["count"] == 1:
            db.table("requests").update_item(
                Key={"shop_id": shop_id, "request_id": request_id},
                UpdateExpression="SET #it[0].#d = :d",
                ExpressionAttributeNames={"#it": "items", "#d": "decision"},
                ExpressionAttributeValues={
                    ":d": {"decision": "refund", "note": "Của lần gọi kia.", "decided_at": "2026-12-03T01:00:00Z"}
                },
            )
        return row

    monkeypatch.setattr(inbox, "_load", load_then_let_the_other_win)
    response = decide(seller, built.request_id, [entry("i2", "reject"), entry("i1", "reject")])

    assert response["statusCode"] == 409
    assert error_code(response) == "already_decided"
    items = request_row(built.shop_id, built.request_id)["items"]
    assert items[0]["decision"]["note"] == "Của lần gọi kia."
    assert items[1]["decision"] is None  # all or nothing
    assert audit_rows(built.request_id) == []
