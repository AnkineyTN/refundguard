"""Endpoint 16: reopen a request (api.md section 5), and what the buyer's order lookup (19) then shows."""

from __future__ import annotations

from typing import Any

import pytest
from boto3.dynamodb.conditions import Key

from app import db
from tests.catalog_helpers import lock_line, lookup, new_request_id
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.inbox.conftest import Built, Line, build_request, order_row, request_row
from tests.seller_helpers import Seller, call

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

MISSING = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"


def reopen(seller: Seller, request_id: str) -> dict[str, Any]:
    return call("POST", f"/api/seller/requests/{request_id}/reopen", cookie=seller.cookie)


def two_items(seller: Seller, **options: Any) -> Built:
    return build_request(
        seller,
        lines=[Line(label="trusted", score=93, verdict=True), Line(label="need_more_evidence", score=64, verdict=True)],
        **options,
    )


def audit_actions(request_id: str) -> list[str]:
    rows = db.table("audit_log").query(KeyConditionExpression=Key("request_id").eq(request_id))["Items"]
    return [str(row["action"]) for row in rows]


def test_reopening_marks_the_request_and_returns_the_page(seller: Seller) -> None:
    built = two_items(seller)
    response = reopen(seller, built.request_id)
    assert response["statusCode"] == 200, response["body"]
    detail = json_body(response)
    assert_matches_schema("request_detail", detail)
    assert detail["status"] == "reopened"
    assert request_row(built.shop_id, built.request_id)["status"] == "reopened"


def test_the_locks_of_the_request_are_removed_and_those_of_other_orders_stay(seller: Seller) -> None:
    mine = two_items(seller)
    third = build_request(seller, lines=[Line(), Line()])
    assert order_row(mine.shop_id, mine.order_code)["active_requests"] == {"i1": mine.request_id, "i2": mine.request_id}

    assert reopen(seller, mine.request_id)["statusCode"] == 200

    assert order_row(mine.shop_id, mine.order_code)["active_requests"] == {}
    assert order_row(third.shop_id, third.order_code)["active_requests"] == {
        "i1": third.request_id,
        "i2": third.request_id,
    }


def test_only_the_lines_of_this_request_are_freed_in_a_shared_order(seller: Seller) -> None:
    """Two requests on one order, one line each: reopening the first frees i1 and keeps the lock of i2."""
    first = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True), Line()], lock=False)
    # the builder made an order of two lines for `first`; keep only i1 in the request and give i2 to another request
    db.table("requests").update_item(
        Key={"shop_id": first.shop_id, "request_id": first.request_id},
        UpdateExpression="SET #i = :one",
        ExpressionAttributeNames={"#i": "items"},
        ExpressionAttributeValues={":one": request_row(first.shop_id, first.request_id)["items"][:1]},
    )
    second = new_request_id()
    lock_line(first.shop_id, first.order_code, "i1", first.request_id)
    lock_line(first.shop_id, first.order_code, "i2", second)

    assert reopen(seller, first.request_id)["statusCode"] == 200
    assert order_row(first.shop_id, first.order_code)["active_requests"] == {"i2": second}


def test_a_second_reopen_is_409_invalid_state(seller: Seller) -> None:
    built = two_items(seller)
    assert reopen(seller, built.request_id)["statusCode"] == 200
    response = reopen(seller, built.request_id)
    assert response["statusCode"] == 409
    assert error_code(response) == "invalid_state"


def test_a_lock_that_now_belongs_to_another_request_cancels_the_whole_reopen(seller: Seller) -> None:
    """The transaction is all or nothing: the status stays and the other lines keep their locks."""
    built = two_items(seller)
    db.table("orders").update_item(
        Key={"shop_id": built.shop_id, "order_code": built.order_code},
        UpdateExpression="SET active_requests.#i = :rid",
        ExpressionAttributeNames={"#i": "i2"},
        ExpressionAttributeValues={":rid": MISSING},
    )
    response = reopen(seller, built.request_id)
    assert response["statusCode"] == 409
    assert error_code(response) == "invalid_state"
    assert request_row(built.shop_id, built.request_id)["status"] == "ready"
    assert order_row(built.shop_id, built.order_code)["active_requests"] == {"i1": built.request_id, "i2": MISSING}
    assert audit_actions(built.request_id) == []


def test_reopen_writes_one_request_reopened_line(seller: Seller) -> None:
    built = two_items(seller)
    reopen(seller, built.request_id)
    assert audit_actions(built.request_id) == ["request_reopened"]
    (entry,) = json_body(call("GET", f"/api/seller/requests/{built.request_id}", cookie=seller.cookie))["log"]
    assert entry["action"] == "request_reopened"
    assert entry["actor"] == "seller"
    assert "Phạm" not in (entry["detail_vi"] or "")


def test_the_buyer_lookup_shows_the_freed_lines_without_a_request(seller: Seller, fake_clock: FakeClock) -> None:
    built = two_items(seller)

    def has_active_request() -> dict[str, bool]:
        response = lookup(built.shop_id, built.order_code)
        if response["statusCode"] == 409:  # every line is taken: "Đơn này đã gửi yêu cầu"
            return {"i1": True, "i2": True}
        assert response["statusCode"] == 200, response["body"]
        return {item["item_id"]: item["has_active_request"] for item in json_body(response)["items"]}

    assert has_active_request() == {"i1": True, "i2": True}
    assert reopen(seller, built.request_id)["statusCode"] == 200
    response = lookup(built.shop_id, built.order_code)
    assert response["statusCode"] == 200, response["body"]
    assert [(item["item_id"], item["has_active_request"]) for item in json_body(response)["items"]] == [
        ("i1", False),
        ("i2", False),
    ]


def test_the_order_list_no_longer_shows_the_reopened_request(seller: Seller) -> None:
    built = two_items(seller)
    reopen(seller, built.request_id)
    orders = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))["items"]
    assert [order["active_requests"] for order in orders if order["order_code"] == built.order_code] == [[]]


def test_an_unknown_request_is_404(seller: Seller) -> None:
    response = reopen(seller, MISSING)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"


def test_a_shop_cannot_reopen_the_request_of_another_shop(seller: Seller, other_seller: Seller) -> None:
    theirs = two_items(other_seller)
    response = reopen(seller, theirs.request_id)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"
    assert request_row(theirs.shop_id, theirs.request_id)["status"] == "ready"
    assert order_row(theirs.shop_id, theirs.order_code)["active_requests"] == {
        "i1": theirs.request_id,
        "i2": theirs.request_id,
    }
    assert audit_actions(theirs.request_id) == []


def test_reopening_needs_a_session() -> None:
    assert call("POST", f"/api/seller/requests/{MISSING}/reopen")["statusCode"] == 401
