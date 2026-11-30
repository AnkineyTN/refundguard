"""Endpoints 13 and 14: `quantity`, `line_value_vnd` and the `order_code=` filter of the inbox (api.md section 5)."""

from __future__ import annotations

import copy
from datetime import timedelta
from typing import Any

import pytest

from app import clock, db, ids
from tests.contract_schema import assert_matches_schema
from tests.events import json_body
from tests.fake_clock import FakeClock
from tests.inbox.conftest import Built, Line, build_request, get_detail
from tests.seller_helpers import Seller, call

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

CODE = "DH-7K2Q9M"


def inbox(seller: Seller, **query: str) -> dict[str, Any]:
    response = call("GET", "/api/seller/requests", cookie=seller.cookie, query=query or None)
    assert response["statusCode"] == 200, response["body"]
    body: dict[str, Any] = json_body(response)
    assert_matches_schema("request_list", body)
    return body


def ids_of(body: dict[str, Any]) -> list[str]:
    return [entry["request_id"] for entry in body["items"]]


def another_request_of(built: Built, *, status: str = "ready", minutes: int = 5) -> str:
    """A second request on the same order (a line reopened and sent again): the row of `built` copied with a new id,
    `minutes` after now."""
    row = db.get_item("requests", {"shop_id": built.shop_id, "request_id": built.request_id})
    assert row is not None
    copied = copy.deepcopy(row)
    moment = clock.now() + timedelta(minutes=minutes)
    request_id = ids.new_ulid(int(moment.timestamp() * 1000))
    copied.update(request_id=request_id, status=status, created_at=clock.iso_utc(moment))
    db.table("requests").put_item(Item=copied)
    return request_id


# ---------------------------------------------------------------------------- quantity and line value


def test_the_inbox_and_the_page_carry_the_quantity_and_the_line_value(seller: Seller) -> None:
    built = build_request(
        seller,
        lines=[
            Line(label="trusted", score=90, verdict=True, quantity=3),
            Line(label="need_more_evidence", score=60, verdict=True),
        ],
    )
    (entry,) = inbox(seller)["items"]
    assert [(i["price_vnd"], i["quantity"], i["line_value_vnd"]) for i in entry["items"]] == [
        (100_000, 3, 300_000),
        (200_000, 1, 200_000),
    ]
    detail = get_detail(seller, built.request_id)
    assert_matches_schema("request_detail", detail)
    assert [(i["price_vnd"], i["quantity"], i["line_value_vnd"]) for i in detail["items"]] == [
        (100_000, 3, 300_000),
        (200_000, 1, 200_000),
    ]
    assert detail["order"]["order_value_vnd"] == 500_000


def test_a_row_from_before_quantities_has_one_unit_at_the_price(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True, legacy=True)])
    row = db.get_item("requests", {"shop_id": built.shop_id, "request_id": built.request_id})
    assert row is not None and "quantity" not in row["items"][0] and "line_value_vnd" not in row["items"][0]
    (entry,) = inbox(seller)["items"]
    assert (entry["items"][0]["quantity"], entry["items"][0]["line_value_vnd"]) == (1, 100_000)
    detail = get_detail(seller, built.request_id)
    assert_matches_schema("request_detail", detail)
    assert (detail["items"][0]["quantity"], detail["items"][0]["line_value_vnd"]) == (1, 100_000)


def test_the_value_of_a_request_row_is_the_copy_not_the_order_now(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True, quantity=2)])
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET #it[0].quantity = :q, #it[0].line_value_vnd = :v",
        ExpressionAttributeNames={"#it": "items"},
        ExpressionAttributeValues={":q": 5, ":v": 500_000},
    )
    (entry,) = inbox(seller)["items"]
    assert (entry["items"][0]["quantity"], entry["items"][0]["line_value_vnd"]) == (5, 500_000)


# ------------------------------------------------------------------------------------- order_code=


def test_order_code_lists_only_the_requests_of_that_order_newest_first(seller: Seller, fake_clock: FakeClock) -> None:
    other = build_request(seller, lines=[Line(label="suspected_fake", score=10, verdict=True)])
    fake_clock.advance(60)
    first = build_request(seller, lines=[Line(label="suspected_fake", score=10, verdict=True)], order_code=CODE)
    second = another_request_of(first, status="needs_human", minutes=5)
    third = another_request_of(first, minutes=10)
    # Newest first, not by risk: the `needs_human` request would lead a risk order.
    assert ids_of(inbox(seller, order_code=CODE)) == [third, second, first.request_id]
    assert other.request_id not in ids_of(inbox(seller, order_code=CODE))


def test_without_order_code_the_inbox_still_sorts_by_risk(seller: Seller, fake_clock: FakeClock) -> None:
    trusted = build_request(seller, lines=[Line(label="trusted", score=95, verdict=True)])
    fake_clock.advance(60)
    fake = build_request(seller, lines=[Line(label="suspected_fake", score=10, verdict=True)])
    assert ids_of(inbox(seller)) == [fake.request_id, trusted.request_id]


def test_order_code_lists_every_request_even_one_with_only_group_c_items(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(group="not_verifiable")], order_code=CODE)
    assert ids_of(inbox(seller)) == []
    assert ids_of(inbox(seller, order_code=CODE)) == [built.request_id]
    (entry,) = inbox(seller, order_code=CODE)["items"]
    assert entry["label"] == "not_photo_verified"


def test_order_code_is_normalized_like_an_order_code(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True)], order_code=CODE)
    for typed in ("dh-7k2q9m", "  DH-7K2Q9M ", "dh - 7k2q9m", "Dh-7K2q9M"):
        assert ids_of(inbox(seller, order_code=typed)) == [built.request_id], typed


def test_label_and_status_still_apply_with_order_code(seller: Seller) -> None:
    built = build_request(
        seller,
        lines=[Line(label="trusted", score=90, verdict=True), Line(group="not_verifiable")],
        order_code=CODE,
    )
    reopened = another_request_of(built, status="reopened", minutes=5)
    assert set(ids_of(inbox(seller, order_code=CODE))) == {built.request_id, reopened}
    assert ids_of(inbox(seller, order_code=CODE, label="trusted", status="ready")) == [built.request_id]
    assert ids_of(inbox(seller, order_code=CODE, label="not_photo_verified")) == [reopened, built.request_id]
    assert ids_of(inbox(seller, order_code=CODE, label="suspected_fake")) == []
    assert ids_of(inbox(seller, order_code=CODE, status="reopened")) == [reopened]
    assert ids_of(inbox(seller, order_code=CODE, status="capturing")) == []


def test_an_empty_order_code_is_the_same_as_none(seller: Seller) -> None:
    mine = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True)])
    build_request(seller, lines=[Line(group="not_verifiable")])
    assert ids_of(inbox(seller, order_code="")) == [mine.request_id]
    assert ids_of(inbox(seller, order_code="   ")) == [mine.request_id]


def test_an_order_code_without_requests_gives_an_empty_list(seller: Seller) -> None:
    build_request(seller, lines=[Line(label="trusted", score=90, verdict=True)], order_code=CODE)
    assert inbox(seller, order_code="DH-NOPE99")["items"] == []


def test_a_shop_does_not_see_the_requests_of_another_shop_with_the_same_order_code(
    seller: Seller, other_seller: Seller
) -> None:
    mine = build_request(seller, lines=[Line(label="trusted", score=90, verdict=True)], order_code=CODE)
    theirs = build_request(other_seller, lines=[Line(label="trusted", score=90, verdict=True)], order_code=CODE)
    assert ids_of(inbox(seller, order_code=CODE)) == [mine.request_id]
    assert ids_of(inbox(other_seller, order_code=CODE)) == [theirs.request_id]
