"""Endpoints 10, 11 and 12 with quantities (C2e): order lines carry a quantity and a line value."""

from __future__ import annotations

from typing import Any

import pytest

from app import db
from tests.catalog_helpers import add_product
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.seller_helpers import Seller, call


def post_order(seller: Seller, code: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return call("POST", "/api/seller/orders", body={"order_code": code, "items": items}, cookie=seller.cookie)


@pytest.mark.parametrize("quantity", [1, 3, 99])
def test_a_line_value_is_the_price_times_the_quantity(seller: Seller, quantity: int) -> None:
    cup = add_product(seller, "Cốc", 120_000)
    response = post_order(seller, "DH-QTY001", [{"product_id": cup["product_id"], "quantity": quantity}])
    assert response["statusCode"] == 201
    body = json_body(response)
    assert_matches_schema("order", body)
    assert body["items"][0]["quantity"] == quantity
    assert body["items"][0]["line_value_vnd"] == 120_000 * quantity
    assert body["order_value_vnd"] == 120_000 * quantity
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-QTY001"})
    assert row is not None
    assert row["items"][0]["quantity"] == quantity


@pytest.mark.parametrize("quantity", [0, 100, -1, 1.5, "2", None])
def test_a_quantity_out_of_range_is_400(seller: Seller, quantity: Any) -> None:
    cup = add_product(seller)
    response = post_order(seller, "DH-QTY002", [{"product_id": cup["product_id"], "quantity": quantity}])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    fields = [f["field"] for f in json_body(response)["error"]["details"]["fields"]]
    assert fields == ["items.0.quantity"]
    assert_matches_schema("api_error_response", json_body(response))
    assert db.table("orders").scan()["Items"] == []


def test_a_missing_quantity_is_one(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 90_000)
    body = json_body(post_order(seller, "DH-QTY003", [{"product_id": cup["product_id"]}]))
    assert (body["items"][0]["quantity"], body["items"][0]["line_value_vnd"]) == (1, 90_000)


def test_the_order_value_is_the_sum_of_the_line_values(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 120_000)
    plate = add_product(seller, "Đĩa", 80_000)
    items = [
        {"product_id": cup["product_id"], "quantity": 3},
        {"product_id": plate["product_id"], "quantity": 2, "price_vnd": 70_000},
    ]
    body = json_body(post_order(seller, "DH-QTY004", items))
    assert [i["line_value_vnd"] for i in body["items"]] == [360_000, 140_000]
    assert body["order_value_vnd"] == 500_000


def test_two_lines_of_one_product_are_400_at_the_second_line(seller: Seller) -> None:
    cup = add_product(seller)
    plate = add_product(seller, "Đĩa")
    items = [
        {"product_id": cup["product_id"]},
        {"product_id": plate["product_id"]},
        {"product_id": cup["product_id"], "quantity": 2},
    ]
    response = post_order(seller, "DH-DUP001", items)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["items.2.product_id"]
    assert_matches_schema("api_error_response", json_body(response))
    assert db.table("orders").scan()["Items"] == []


def test_a_new_order_has_no_requests(seller: Seller) -> None:
    cup = add_product(seller)
    body = json_body(post_order(seller, "DH-QTY005", [{"product_id": cup["product_id"]}]))
    assert body["has_requests"] is False
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-QTY005"})
    assert row is not None and row["has_requests"] is False


def test_the_list_shows_quantity_line_value_and_has_requests(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 100_000)
    post_order(seller, "DH-LIST01", [{"product_id": cup["product_id"], "quantity": 4}])
    body = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))
    assert_matches_schema("order_list", body)
    [order] = body["items"]
    assert (order["items"][0]["quantity"], order["items"][0]["line_value_vnd"]) == (4, 400_000)
    assert order["has_requests"] is False
    assert order["active_requests"] == []


def test_a_row_without_quantity_or_has_requests_is_read_as_one_and_false(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 100_000)
    post_order(seller, "DH-OLD001", [{"product_id": cup["product_id"]}])
    db.table("orders").update_item(
        Key={"shop_id": seller.shop_id, "order_code": "DH-OLD001"},
        UpdateExpression="REMOVE has_requests SET #items = :items",
        ExpressionAttributeNames={"#items": "items"},
        ExpressionAttributeValues={
            ":items": [{"item_id": "i1", "product_id": cup["product_id"], "product_name": "Cốc", "price_vnd": 100_000}]
        },
    )
    body = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))
    assert_matches_schema("order_list", body)
    order = body["items"][0]
    assert order["has_requests"] is False
    assert (order["items"][0]["quantity"], order["items"][0]["line_value_vnd"]) == (1, 100_000)


def test_a_trial_order_has_different_products_and_quantities_of_one_to_three(seller: Seller) -> None:
    samples = {add_product(seller, f"Mẫu {n}", 10_000 * (n + 1), sample=True)["product_id"] for n in range(3)}
    quantities: set[int] = set()
    for _ in range(60):
        response = call("POST", "/api/seller/orders/trial", cookie=seller.cookie)
        assert response["statusCode"] == 201
        body = json_body(response)
        assert_matches_schema("order", body)
        product_ids = [line["product_id"] for line in body["items"]]
        assert len(set(product_ids)) == len(product_ids)
        assert set(product_ids) <= samples
        for line in body["items"]:
            assert 1 <= line["quantity"] <= 3
            assert line["line_value_vnd"] == line["price_vnd"] * line["quantity"]
            quantities.add(line["quantity"])
        assert body["order_value_vnd"] == sum(line["line_value_vnd"] for line in body["items"])
    assert quantities == {1, 2, 3}
