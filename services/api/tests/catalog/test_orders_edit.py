"""Endpoints 30 and 31 (C2e): editing and deleting an order that has no request."""

from __future__ import annotations

from typing import Any

import pytest

from app import db
from tests.catalog_helpers import add_order, add_product, lock_line, new_request_id
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.seller_helpers import Seller, call

ULID_ABSENT = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"
CODE = "DH-EDIT01"


def put(seller: Seller, code: str, items: Any) -> dict[str, Any]:
    return call("PUT", f"/api/seller/orders/{code}", body={"items": items}, cookie=seller.cookie)


def delete(seller: Seller, code: str) -> dict[str, Any]:
    return call("DELETE", f"/api/seller/orders/{code}", cookie=seller.cookie)


def row_of(seller: Seller, code: str = CODE) -> dict[str, Any] | None:
    return db.get_item("orders", {"shop_id": seller.shop_id, "order_code": code})


@pytest.fixture
def made(seller: Seller) -> dict[str, Any]:
    """An order of two lines, and the three products of the shop."""
    cup = add_product(seller, "Cốc", 120_000)
    plate = add_product(seller, "Đĩa", 80_000)
    bowl = add_product(seller, "Tô", 60_000)
    add_order(seller, CODE, [{"product_id": cup["product_id"], "quantity": 2}, {"product_id": plate["product_id"]}])
    return {"cup": cup, "plate": plate, "bowl": bowl}


# --------------------------------------------------------------------------------------------- PUT


def test_an_edit_replaces_every_line_and_numbers_them_again(seller: Seller, made: dict[str, Any]) -> None:
    created_at = row_of(seller)["created_at"]  # type: ignore[index]
    response = put(
        seller,
        CODE,
        [
            {"product_id": made["bowl"]["product_id"], "quantity": 5},
            {"product_id": made["cup"]["product_id"], "price_vnd": 100_000},
        ],
    )
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("order", body)
    assert body["order_code"] == CODE
    assert [(i["item_id"], i["product_name"], i["quantity"], i["price_vnd"]) for i in body["items"]] == [
        ("i1", "Tô", 5, 60_000),
        ("i2", "Cốc", 1, 100_000),
    ]
    assert [i["line_value_vnd"] for i in body["items"]] == [300_000, 100_000]
    assert body["order_value_vnd"] == 400_000
    assert (body["has_requests"], body["active_requests"]) == (False, [])
    row = row_of(seller)
    assert row is not None
    assert row["order_value_vnd"] == 400_000
    assert [i["item_id"] for i in row["items"]] == ["i1", "i2"]
    assert row["created_at"] == created_at
    assert row["active_requests"] == {}


def test_an_edit_may_shorten_the_order_to_one_line(seller: Seller, made: dict[str, Any]) -> None:
    body = json_body(put(seller, CODE, [{"product_id": made["plate"]["product_id"], "quantity": 99}]))
    assert [i["item_id"] for i in body["items"]] == ["i1"]
    assert body["order_value_vnd"] == 80_000 * 99


def test_the_code_in_the_path_is_normalized(seller: Seller, made: dict[str, Any]) -> None:
    response = put(seller, "dh-edit01", [{"product_id": made["bowl"]["product_id"]}])
    assert response["statusCode"] == 200
    assert json_body(response)["order_code"] == CODE


def test_an_edit_keeps_is_trial(seller: Seller) -> None:
    sample = add_product(seller, "Mẫu", sample=True)
    trial = json_body(call("POST", "/api/seller/orders/trial", cookie=seller.cookie))
    body = json_body(put(seller, trial["order_code"], [{"product_id": sample["product_id"], "quantity": 2}]))
    assert body["is_trial"] is True


def test_an_order_with_a_request_is_409_and_does_not_change(seller: Seller, made: dict[str, Any]) -> None:
    db.table("orders").update_item(
        Key={"shop_id": seller.shop_id, "order_code": CODE},
        UpdateExpression="SET has_requests = :yes",
        ExpressionAttributeValues={":yes": True},
    )
    before = row_of(seller)
    response = put(seller, CODE, [{"product_id": made["bowl"]["product_id"]}])
    assert response["statusCode"] == 409
    assert error_code(response) == "order_has_requests"
    assert_matches_schema("api_error_response", json_body(response))
    assert row_of(seller) == before


def test_an_order_with_a_lock_is_409_even_without_the_flag(seller: Seller, made: dict[str, Any]) -> None:
    lock_line(seller.shop_id, CODE, "i1", new_request_id())
    before = row_of(seller)
    response = put(seller, CODE, [{"product_id": made["bowl"]["product_id"]}])
    assert response["statusCode"] == 409
    assert error_code(response) == "order_has_requests"
    assert row_of(seller) == before


def test_the_write_itself_is_conditional(seller: Seller, made: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """A request that arrives between the read and the write still stops the edit and the delete."""
    from app import orders

    real = orders.find_order

    def find_then_lock(shop_id: str, code: str) -> Any:
        row = real(shop_id, code)
        lock_line(seller.shop_id, CODE, "i1", new_request_id())  # the buyer's request lands right after the read
        return row

    monkeypatch.setattr(orders, "find_order", find_then_lock)
    before_items = row_of(seller)["items"]  # type: ignore[index]
    response = put(seller, CODE, [{"product_id": made["bowl"]["product_id"]}])
    assert response["statusCode"] == 409
    assert error_code(response) == "order_has_requests"
    assert row_of(seller)["items"] == before_items  # type: ignore[index]
    assert delete(seller, CODE)["statusCode"] == 409
    assert row_of(seller) is not None


def test_an_order_that_does_not_exist_is_404(seller: Seller, made: dict[str, Any]) -> None:
    for code in ("DH-NOPE00", "x", "đơn hàng"):
        response = put(seller, code, [{"product_id": made["bowl"]["product_id"]}])
        assert response["statusCode"] == 404, code
        assert error_code(response) == "order_not_found"
        assert delete(seller, code)["statusCode"] == 404


def test_another_shops_order_is_404_and_does_not_change(
    seller: Seller, other_seller: Seller, made: dict[str, Any]
) -> None:
    mine = add_product(other_seller, "Của B")
    before = row_of(seller)
    assert put(other_seller, CODE, [{"product_id": mine["product_id"]}])["statusCode"] == 404
    assert delete(other_seller, CODE)["statusCode"] == 404
    assert row_of(seller) == before


def test_a_product_the_shop_does_not_have_is_404_and_nothing_changes(seller: Seller, made: dict[str, Any]) -> None:
    before = row_of(seller)
    response = put(seller, CODE, [{"product_id": made["bowl"]["product_id"]}, {"product_id": ULID_ABSENT}])
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"
    assert row_of(seller) == before


def test_another_shops_product_cannot_be_put_on_an_order(
    seller: Seller, other_seller: Seller, made: dict[str, Any]
) -> None:
    theirs = add_product(other_seller)
    before = row_of(seller)
    assert put(seller, CODE, [{"product_id": theirs["product_id"]}])["statusCode"] == 404
    assert row_of(seller) == before


def test_an_edit_with_one_product_twice_is_400_at_the_second_line(seller: Seller, made: dict[str, Any]) -> None:
    before = row_of(seller)
    cup = made["cup"]["product_id"]
    response = put(seller, CODE, [{"product_id": cup}, {"product_id": made["bowl"]["product_id"]}, {"product_id": cup}])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["items.2.product_id"]
    assert row_of(seller) == before


@pytest.mark.parametrize("quantity", [0, 100, None])
def test_a_bad_quantity_in_an_edit_is_400(seller: Seller, made: dict[str, Any], quantity: Any) -> None:
    before = row_of(seller)
    response = put(seller, CODE, [{"product_id": made["bowl"]["product_id"], "quantity": quantity}])
    assert response["statusCode"] == 400
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["items.0.quantity"]
    assert row_of(seller) == before


@pytest.mark.parametrize(
    "body",
    [{}, {"items": []}, {"order_code": "DH-OTHER1", "items": [{"product_id": ULID_ABSENT}]}, {"items": "x"}],
)
def test_a_bad_edit_body_is_400(seller: Seller, made: dict[str, Any], body: dict[str, Any]) -> None:
    before = row_of(seller)
    response = call("PUT", f"/api/seller/orders/{CODE}", body=body, cookie=seller.cookie)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert row_of(seller) == before


# ------------------------------------------------------------------------------------------ DELETE


def test_an_order_without_requests_can_be_deleted(seller: Seller, made: dict[str, Any]) -> None:
    response = delete(seller, CODE)
    assert response["statusCode"] == 204
    assert response["body"] in ("", None)
    assert row_of(seller) is None
    assert json_body(call("GET", "/api/seller/orders", cookie=seller.cookie)) == {"items": []}
    assert delete(seller, CODE)["statusCode"] == 404


def test_deleting_an_order_leaves_the_products(seller: Seller, made: dict[str, Any]) -> None:
    delete(seller, CODE)
    assert len(json_body(call("GET", "/api/seller/products", cookie=seller.cookie))["items"]) == 3


def test_an_order_with_a_request_cannot_be_deleted(seller: Seller, made: dict[str, Any]) -> None:
    db.table("orders").update_item(
        Key={"shop_id": seller.shop_id, "order_code": CODE},
        UpdateExpression="SET has_requests = :yes",
        ExpressionAttributeValues={":yes": True},
    )
    response = delete(seller, CODE)
    assert response["statusCode"] == 409
    assert error_code(response) == "order_has_requests"
    assert_matches_schema("api_error_response", json_body(response))
    assert row_of(seller) is not None


def test_an_order_with_a_lock_cannot_be_deleted(seller: Seller, made: dict[str, Any]) -> None:
    lock_line(seller.shop_id, CODE, "i2", new_request_id())
    assert delete(seller, CODE)["statusCode"] == 409
    assert row_of(seller) is not None


def test_a_row_without_has_requests_can_be_edited_and_deleted(seller: Seller, made: dict[str, Any]) -> None:
    db.table("orders").update_item(
        Key={"shop_id": seller.shop_id, "order_code": CODE}, UpdateExpression="REMOVE has_requests"
    )
    assert put(seller, CODE, [{"product_id": made["bowl"]["product_id"]}])["statusCode"] == 200
    db.table("orders").update_item(
        Key={"shop_id": seller.shop_id, "order_code": CODE}, UpdateExpression="REMOVE has_requests"
    )
    assert delete(seller, CODE)["statusCode"] == 204


def test_another_shop_cannot_delete_an_order(seller: Seller, other_seller: Seller, made: dict[str, Any]) -> None:
    assert delete(other_seller, CODE)["statusCode"] == 404
    assert row_of(seller) is not None


def test_put_and_delete_need_a_session() -> None:
    assert call("PUT", f"/api/seller/orders/{CODE}", body={"items": [{"product_id": ULID_ABSENT}]})["statusCode"] == 401
    assert call("DELETE", f"/api/seller/orders/{CODE}")["statusCode"] == 401


# ------------------------------------------------------------- order of the errors, rows of other shapes

BAD_ITEMS: list[Any] = [[], [{"product_id": "x", "quantity": 0}]]


@pytest.mark.parametrize("items", BAD_ITEMS)
def test_a_missing_order_with_a_bad_body_is_404(seller: Seller, items: Any) -> None:
    response = put(seller, "DH-NOPE01", items)
    assert response["statusCode"] == 404
    assert error_code(response) == "order_not_found"


@pytest.mark.parametrize("items", BAD_ITEMS)
def test_another_shops_order_with_a_bad_body_is_404(
    seller: Seller, other_seller: Seller, made: dict[str, Any], items: Any
) -> None:
    response = put(other_seller, CODE, items)
    assert response["statusCode"] == 404
    assert error_code(response) == "order_not_found"


@pytest.mark.parametrize("items", BAD_ITEMS)
def test_a_locked_order_with_a_bad_body_is_409(seller: Seller, made: dict[str, Any], items: Any) -> None:
    lock_line(seller.shop_id, CODE, "i1", new_request_id())
    response = put(seller, CODE, items)
    assert response["statusCode"] == 409
    assert error_code(response) == "order_has_requests"


def test_an_order_with_has_requests_and_a_bad_body_is_409(seller: Seller, made: dict[str, Any]) -> None:
    db.table("orders").update_item(
        Key={"shop_id": seller.shop_id, "order_code": CODE},
        UpdateExpression="SET has_requests = :yes",
        ExpressionAttributeValues={":yes": True},
    )
    response = put(seller, CODE, [])
    assert response["statusCode"] == 409
    assert error_code(response) == "order_has_requests"


def test_a_row_without_active_requests_can_be_edited_and_deleted(seller: Seller, made: dict[str, Any]) -> None:
    key = {"shop_id": seller.shop_id, "order_code": CODE}
    db.table("orders").update_item(Key=key, UpdateExpression="REMOVE active_requests")
    assert put(seller, CODE, [{"product_id": made["bowl"]["product_id"]}])["statusCode"] == 200
    db.table("orders").update_item(Key=key, UpdateExpression="REMOVE active_requests")
    assert delete(seller, CODE)["statusCode"] == 204
    assert row_of(seller) is None


def test_the_order_rows_lines_carry_line_value_vnd_after_an_edit(seller: Seller, made: dict[str, Any]) -> None:
    put(seller, CODE, [{"product_id": made["bowl"]["product_id"], "quantity": 4, "price_vnd": 1_000}])
    row = row_of(seller)
    assert row is not None
    assert [(i["quantity"], i["line_value_vnd"]) for i in row["items"]] == [(4, 4_000)]
