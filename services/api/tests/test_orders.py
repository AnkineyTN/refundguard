"""Endpoints 9 to 12 (api.md section 5): order code suggestion, new orders, trial orders and the order list."""

from __future__ import annotations

import re
from typing import Any

import pytest

from app import db
from tests.catalog_helpers import add_order, add_product, lock_line, new_request_id, put_request
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, call, make_seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

ULID_ABSENT = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"


@pytest.fixture
def seller() -> Seller:
    return make_seller()


@pytest.fixture
def other_seller() -> Seller:
    return make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")


def post_order(seller: Seller, body: Any) -> dict[str, Any]:
    return call("POST", "/api/seller/orders", body=body, cookie=seller.cookie)


def lines_of(seller: Seller, count: int) -> list[dict[str, Any]]:
    """`count` order lines, each of a product of its own (an order never holds one product twice)."""
    return [{"product_id": add_product(seller, f"Món {n}")["product_id"]} for n in range(count)]


# ------------------------------------------------------------------------------------ 9: suggestion


def test_the_suggestion_is_dh_and_six_characters(seller: Seller) -> None:
    response = call("GET", "/api/seller/order-code-suggestion", cookie=seller.cookie)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("order_code_suggestion", body)
    assert re.fullmatch(r"DH-[A-Z2-9]{6}", body["order_code"])
    assert not set(body["order_code"][3:]) & set("01ILO")


def test_suggestions_differ_between_calls(seller: Seller) -> None:
    codes = {
        json_body(call("GET", "/api/seller/order-code-suggestion", cookie=seller.cookie))["order_code"]
        for _ in range(8)
    }
    assert len(codes) == 8


def test_a_code_the_shop_already_has_is_not_suggested(seller: Seller, monkeypatch: pytest.MonkeyPatch) -> None:
    product = add_product(seller)
    add_order(seller, "DH-AAAAAA", [{"product_id": product["product_id"]}])
    drawn = iter(["DH-AAAAAA", "DH-BBBBBB"])
    monkeypatch.setattr("app.ids.new_order_code", lambda: next(drawn))
    body = json_body(call("GET", "/api/seller/order-code-suggestion", cookie=seller.cookie))
    assert body["order_code"] == "DH-BBBBBB"


def test_the_suggestion_needs_a_session() -> None:
    assert call("GET", "/api/seller/order-code-suggestion")["statusCode"] == 401


# ------------------------------------------------------------------------------------- 10: new order


def test_an_order_of_one_line_takes_the_products_price(seller: Seller) -> None:
    product = add_product(seller, "Cốc gốm men lam", 250_000)
    response = post_order(seller, {"order_code": "DH-7K2Q9M", "items": [{"product_id": product["product_id"]}]})
    assert response["statusCode"] == 201
    body = json_body(response)
    assert_matches_schema("order", body)
    assert body["order_code"] == "DH-7K2Q9M"
    assert body["items"] == [
        {
            "item_id": "i1",
            "product_id": product["product_id"],
            "product_name": "Cốc gốm men lam",
            "price_vnd": 250_000,
            "quantity": 1,
            "line_value_vnd": 250_000,
        }
    ]
    assert body["order_value_vnd"] == 250_000
    assert body["is_trial"] is False
    assert body["has_requests"] is False
    assert body["active_requests"] == []


def test_the_order_row_is_what_data_md_describes(seller: Seller) -> None:
    product = add_product(seller, "Cốc", 100_000)
    post_order(
        seller, {"order_code": "DH-ROW001", "items": [{"product_id": product["product_id"], "price_vnd": 90_000}]}
    )
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-ROW001"})
    assert row is not None
    assert row["items"] == [
        {
            "item_id": "i1",
            "product_id": product["product_id"],
            "product_name": "Cốc",
            "price_vnd": 90_000,
            "quantity": 1,
            "line_value_vnd": 90_000,
        }
    ]
    assert row["order_value_vnd"] == 90_000
    assert row["active_requests"] == {}
    assert row["has_requests"] is False
    assert row["is_trial"] is False
    assert row["created_at"].endswith("Z")


def test_an_order_of_ten_lines_numbers_them_in_order(seller: Seller) -> None:
    products = [add_product(seller, f"Món {n}", 10_000 * (n + 1)) for n in range(10)]
    items = [{"product_id": p["product_id"]} for p in products]
    response = post_order(seller, {"order_code": "DH-TEN010", "items": items})
    assert response["statusCode"] == 201
    body = json_body(response)
    assert_matches_schema("order", body)
    assert [item["item_id"] for item in body["items"]] == [f"i{n}" for n in range(1, 11)]
    assert [item["product_name"] for item in body["items"]] == [f"Món {n}" for n in range(10)]
    assert body["order_value_vnd"] == sum(10_000 * (n + 1) for n in range(10))


def test_the_lines_keep_the_order_they_were_sent_in(seller: Seller) -> None:
    cup = add_product(seller, "Cốc gốm men lam", 120_000)
    plate = add_product(seller, "Đĩa", 80_000)
    items = [{"product_id": plate["product_id"]}, {"product_id": cup["product_id"], "quantity": 2}]
    body = json_body(post_order(seller, {"order_code": "DH-TWO002", "items": items}))
    assert_matches_schema("order", body)
    assert [(i["item_id"], i["product_id"]) for i in body["items"]] == [
        ("i1", plate["product_id"]),
        ("i2", cup["product_id"]),
    ]
    assert body["order_value_vnd"] == 80_000 + 120_000 * 2


def test_item_ids_follow_the_order_of_the_lines_not_of_the_products(seller: Seller) -> None:
    plate = add_product(seller, "Plate", 80_000)  # created first, so its id sorts first
    cup = add_product(seller, "Cup", 120_000)
    items = [{"product_id": plate["product_id"]}, {"product_id": cup["product_id"]}]
    body = json_body(post_order(seller, {"order_code": "DH-SEQ003", "items": items}))
    assert [(i["item_id"], i["product_id"]) for i in body["items"]] == [
        ("i1", plate["product_id"]),
        ("i2", cup["product_id"]),
    ]
    assert [i["product_name"] for i in body["items"]] == ["Plate", "Cup"]
    again = json_body(post_order(seller, {"order_code": "DH-SEQ004", "items": [items[1], items[0]]}))
    assert [(i["item_id"], i["product_name"]) for i in again["items"]] == [("i1", "Cup"), ("i2", "Plate")]


def test_a_null_price_is_400_and_a_missing_one_is_the_current_price(seller: Seller) -> None:
    cup = add_product(seller, "Cup", 120_000)
    plate = add_product(seller, "Plate", 80_000)
    items = [{"product_id": cup["product_id"]}, {"product_id": plate["product_id"], "price_vnd": None}]
    response = post_order(seller, {"order_code": "DH-NULL01", "items": items})
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["items.1.price_vnd"]
    assert_matches_schema("api_error_response", json_body(response))
    assert db.table("orders").scan()["Items"] == []
    ok = post_order(seller, {"order_code": "DH-NULL02", "items": [{"product_id": cup["product_id"]}]})
    assert ok["statusCode"] == 201
    assert json_body(ok)["items"][0]["price_vnd"] == 120_000


def test_a_line_may_be_sold_at_another_price(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 120_000)
    plate = add_product(seller, "Đĩa", 80_000)
    items = [{"product_id": cup["product_id"], "price_vnd": 99_000}, {"product_id": plate["product_id"]}]
    body = json_body(post_order(seller, {"order_code": "DH-SALE01", "items": items}))
    assert [i["price_vnd"] for i in body["items"]] == [99_000, 80_000]
    assert body["order_value_vnd"] == 179_000


def test_the_price_on_the_order_does_not_change_the_product(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 120_000)
    post_order(seller, {"order_code": "DH-SALE02", "items": [{"product_id": cup["product_id"], "price_vnd": 1}]})
    listed = json_body(call("GET", "/api/seller/products", cookie=seller.cookie))["items"]
    assert listed[0]["price_vnd"] == 120_000


def test_name_and_price_are_copied_when_the_order_is_made(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 120_000)
    post_order(seller, {"order_code": "DH-COPY01", "items": [{"product_id": cup["product_id"]}]})
    db.table("products").update_item(
        Key={"shop_id": seller.shop_id, "product_id": cup["product_id"]},
        UpdateExpression="SET #n = :n, price_vnd = :p",
        ExpressionAttributeNames={"#n": "name"},
        ExpressionAttributeValues={":n": "Tên mới", ":p": 5},
    )
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-COPY01"})
    assert row is not None
    assert row["items"][0]["product_name"] == "Cốc" and row["items"][0]["price_vnd"] == 120_000


def test_a_product_the_shop_does_not_have_is_404(seller: Seller) -> None:
    cup = add_product(seller)
    items = [{"product_id": cup["product_id"]}, {"product_id": ULID_ABSENT}]
    response = post_order(seller, {"order_code": "DH-LOST01", "items": items})
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"
    assert_matches_schema("api_error_response", json_body(response))
    assert db.table("orders").scan()["Items"] == []  # nothing half-written


def test_another_shops_product_is_404(seller: Seller, other_seller: Seller) -> None:
    theirs = add_product(other_seller)
    response = post_order(seller, {"order_code": "DH-STEAL1", "items": [{"product_id": theirs["product_id"]}]})
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"
    assert db.table("orders").scan()["Items"] == []


def test_a_code_the_shop_already_has_is_409(seller: Seller) -> None:
    cup = add_product(seller)
    items = [{"product_id": cup["product_id"]}]
    assert post_order(seller, {"order_code": "DH-SAME01", "items": items})["statusCode"] == 201
    again = post_order(seller, {"order_code": "DH-SAME01", "items": items})
    assert again["statusCode"] == 409
    assert error_code(again) == "order_code_taken"
    assert_matches_schema("api_error_response", json_body(again))
    assert len(db.table("orders").scan()["Items"]) == 1


def test_a_taken_code_does_not_overwrite_the_first_order(seller: Seller) -> None:
    cup = add_product(seller, "Cốc", 100_000)
    plate = add_product(seller, "Đĩa", 50_000)
    post_order(seller, {"order_code": "DH-SAME02", "items": [{"product_id": cup["product_id"]}]})
    post_order(seller, {"order_code": "DH-SAME02", "items": [{"product_id": plate["product_id"]}]})
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-SAME02"})
    assert row is not None and row["order_value_vnd"] == 100_000


def test_two_shops_may_use_the_same_code(seller: Seller, other_seller: Seller) -> None:
    for shop in (seller, other_seller):
        cup = add_product(shop)
        assert (
            post_order(shop, {"order_code": "DH-BOTH01", "items": [{"product_id": cup["product_id"]}]})["statusCode"]
            == 201
        )


def test_missing_products_are_checked_before_the_code_is_written(seller: Seller) -> None:
    cup = add_product(seller)
    post_order(seller, {"order_code": "DH-BOTH02", "items": [{"product_id": cup["product_id"]}]})
    response = post_order(seller, {"order_code": "DH-BOTH02", "items": [{"product_id": ULID_ABSENT}]})
    assert response["statusCode"] == 404  # the lines are checked before the code is written


@pytest.mark.parametrize(
    "body",
    [
        {"order_code": "DH-BAD001", "items": []},
        {"order_code": "dh-lower", "items": [{"product_id": ULID_ABSENT}]},
        {"order_code": "AB", "items": [{"product_id": ULID_ABSENT}]},
        {"order_code": "DH-BAD002"},
        {"items": [{"product_id": ULID_ABSENT}]},
        {"order_code": "DH-BAD003", "items": [{"product_id": "not-a-ulid"}]},
        {"order_code": "DH-BAD004", "items": [{"product_id": ULID_ABSENT, "price_vnd": 0}]},
        {"order_code": "DH-BAD005", "items": [{"product_id": ULID_ABSENT}], "order_value_vnd": 1},
        {"order_code": "DH-BAD006", "items": [{"product_id": ULID_ABSENT}], "shop_id": "k7m4q2xa"},
    ],
)
def test_a_body_that_breaks_the_schema_is_400(seller: Seller, body: dict[str, Any]) -> None:
    response = post_order(seller, body)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"


def test_eleven_lines_is_400(seller: Seller) -> None:
    cup = add_product(seller)
    response = post_order(seller, {"order_code": "DH-ELEVEN", "items": [{"product_id": cup["product_id"]}] * 11})
    assert response["statusCode"] == 400
    assert db.table("orders").scan()["Items"] == []


# ------------------------------------------------------------------------------------- 11: trial order


def test_a_trial_order_needs_a_sample_product(seller: Seller) -> None:
    add_product(seller)  # not a sample
    response = call("POST", "/api/seller/orders/trial", cookie=seller.cookie)
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"
    assert_matches_schema("api_error_response", json_body(response))
    assert db.table("orders").scan()["Items"] == []


def test_a_trial_order_has_one_or_two_sample_lines(seller: Seller) -> None:
    samples = {add_product(seller, f"Mẫu {n}", 10_000 * (n + 1), sample=True)["product_id"] for n in range(4)}
    plain = add_product(seller, "Không phải mẫu")["product_id"]
    sizes: set[int] = set()
    codes: set[str] = set()
    for _ in range(40):
        response = call("POST", "/api/seller/orders/trial", cookie=seller.cookie)
        assert response["statusCode"] == 201
        body = json_body(response)
        assert_matches_schema("order", body)
        assert body["is_trial"] is True
        assert body["active_requests"] == []
        assert re.fullmatch(r"DH-[A-Z2-9]{6}", body["order_code"])
        lines = body["items"]
        assert [line["item_id"] for line in lines] == [f"i{n}" for n in range(1, len(lines) + 1)]
        ids = [line["product_id"] for line in lines]
        assert set(ids) <= samples and plain not in ids
        assert len(set(ids)) == len(ids)  # one line per product
        assert body["order_value_vnd"] == sum(line["price_vnd"] * line["quantity"] for line in lines)
        assert all(1 <= line["quantity"] <= 3 for line in lines)
        sizes.add(len(lines))
        codes.add(body["order_code"])
    assert sizes == {1, 2}  # both happen
    assert len(codes) == 40


def test_a_trial_line_takes_the_price_of_its_product(seller: Seller) -> None:
    sample = add_product(seller, "Mẫu", 77_000, sample=True)
    body = json_body(call("POST", "/api/seller/orders/trial", cookie=seller.cookie))
    [line] = body["items"]
    assert line["quantity"] in (1, 2, 3)
    assert line == {
        "item_id": "i1",
        "product_id": sample["product_id"],
        "product_name": "Mẫu",
        "price_vnd": 77_000,
        "quantity": line["quantity"],
        "line_value_vnd": 77_000 * line["quantity"],
    }


def test_with_one_sample_the_trial_order_has_one_line(seller: Seller) -> None:
    add_product(seller, "Mẫu", sample=True)
    for _ in range(10):
        assert len(json_body(call("POST", "/api/seller/orders/trial", cookie=seller.cookie))["items"]) == 1


def test_a_trial_order_never_uses_another_shops_samples(seller: Seller, other_seller: Seller) -> None:
    add_product(other_seller, "Mẫu của B", sample=True)
    response = call("POST", "/api/seller/orders/trial", cookie=seller.cookie)
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"


def test_a_trial_order_is_stored_as_trial(seller: Seller) -> None:
    add_product(seller, sample=True)
    code = json_body(call("POST", "/api/seller/orders/trial", cookie=seller.cookie))["order_code"]
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": code})
    assert row is not None and row["is_trial"] is True and row["active_requests"] == {}


# --------------------------------------------------------------------------------------- 12: the list


def test_the_list_is_newest_first(seller: Seller, fake_clock: FakeClock) -> None:
    cup = add_product(seller)
    for code in ("DH-ZZZ001", "DH-AAA002", "DH-MMM003"):  # not in alphabetical order of creation
        add_order(seller, code, [{"product_id": cup["product_id"]}])
        fake_clock.advance(30)
    response = call("GET", "/api/seller/orders", cookie=seller.cookie)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("order_list", body)
    assert [order["order_code"] for order in body["items"]] == ["DH-MMM003", "DH-AAA002", "DH-ZZZ001"]


def test_an_empty_shop_has_an_empty_order_list(seller: Seller) -> None:
    assert json_body(call("GET", "/api/seller/orders", cookie=seller.cookie)) == {"items": []}


def test_the_list_shows_every_locked_line_with_its_request_status_and_label(seller: Seller) -> None:
    add_order(seller, "DH-LOCK01", lines_of(seller, 3))
    first, second = new_request_id(), new_request_id()
    put_request(seller.shop_id, first, status="needs_human", labels={"i1": "suspected_fake", "i2": "trusted"})
    put_request(seller.shop_id, second, status="assessing", labels={"i3": None})
    lock_line(seller.shop_id, "DH-LOCK01", "i1", first)
    lock_line(seller.shop_id, "DH-LOCK01", "i2", first)  # one request can hold several lines
    lock_line(seller.shop_id, "DH-LOCK01", "i3", second)
    body = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))
    assert_matches_schema("order_list", body)
    assert body["items"][0]["active_requests"] == [
        {"request_id": first, "item_id": "i1", "status": "needs_human", "label": "suspected_fake"},
        {"request_id": first, "item_id": "i2", "status": "needs_human", "label": "trusted"},
        {"request_id": second, "item_id": "i3", "status": "assessing", "label": None},
    ]


def test_a_line_with_no_request_is_not_listed(seller: Seller) -> None:
    add_order(seller, "DH-LOCK02", lines_of(seller, 2))
    rid = new_request_id()
    put_request(seller.shop_id, rid, status="ready", labels={"i2": "trusted"})
    lock_line(seller.shop_id, "DH-LOCK02", "i2", rid)
    refs = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))["items"][0]["active_requests"]
    assert [ref["item_id"] for ref in refs] == ["i2"]


def test_a_reopened_request_is_not_listed(seller: Seller) -> None:
    cup = add_product(seller)
    add_order(seller, "DH-LOCK03", [{"product_id": cup["product_id"]}])
    rid = new_request_id()
    put_request(seller.shop_id, rid, status="reopened", labels={"i1": "need_more_evidence"})
    lock_line(seller.shop_id, "DH-LOCK03", "i1", rid)
    body = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))
    assert body["items"][0]["active_requests"] == []


def test_the_requests_table_is_read_once_per_list_and_only_when_a_line_is_locked(
    seller: Seller, monkeypatch: pytest.MonkeyPatch
) -> None:
    cup = add_product(seller)
    add_order(seller, "DH-READ01", [{"product_id": cup["product_id"]}])
    add_order(seller, "DH-READ02", [{"product_id": cup["product_id"]}])
    add_order(seller, "DH-READ03", lines_of(seller, 2))
    read: list[str] = []
    real = db.query_by_shop

    def spy(name: Any, shop_id: str, **kwargs: Any) -> Any:
        read.append(name)
        return real(name, shop_id, **kwargs)

    monkeypatch.setattr(db, "query_by_shop", spy)
    call("GET", "/api/seller/orders", cookie=seller.cookie)
    assert read == ["orders"]  # nothing is locked: no read of requests at all

    for code, line in (("DH-READ01", "i1"), ("DH-READ02", "i1"), ("DH-READ03", "i2")):
        rid = new_request_id()
        put_request(seller.shop_id, rid, status="ready", labels={line: "trusted"})
        lock_line(seller.shop_id, code, line, rid)
    read.clear()
    body = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))
    assert read == ["orders", "requests"]
    assert sum(len(order["active_requests"]) for order in body["items"]) == 3


def test_another_shops_request_is_not_shown_on_my_order(seller: Seller, other_seller: Seller) -> None:
    """A lock names a request of the same shop only; a request of shop B with the same id is out of reach."""
    cup = add_product(seller)
    add_order(seller, "DH-LOCK04", [{"product_id": cup["product_id"]}])
    rid = new_request_id()
    put_request(other_seller.shop_id, rid, status="ready", labels={"i1": "trusted"})
    lock_line(seller.shop_id, "DH-LOCK04", "i1", rid)
    assert json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))["items"][0]["active_requests"] == []


def test_a_shop_lists_only_its_own_orders(seller: Seller, other_seller: Seller) -> None:
    add_order(seller, "DH-MINE01", [{"product_id": add_product(seller)["product_id"]}])
    add_order(other_seller, "DH-THEIRS", [{"product_id": add_product(other_seller)["product_id"]}])
    mine = json_body(call("GET", "/api/seller/orders", cookie=seller.cookie))
    theirs = json_body(call("GET", "/api/seller/orders", cookie=other_seller.cookie))
    assert [order["order_code"] for order in mine["items"]] == ["DH-MINE01"]
    assert [order["order_code"] for order in theirs["items"]] == ["DH-THEIRS"]
    assert "DH-THEIRS" not in call("GET", "/api/seller/orders", cookie=seller.cookie)["body"]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/seller/products", None),
        ("GET", "/api/seller/order-code-suggestion", None),
        ("POST", "/api/seller/orders", {"order_code": "DH-NOAUTH", "items": [{"product_id": ULID_ABSENT}]}),
        ("POST", "/api/seller/orders/trial", None),
        ("GET", "/api/seller/orders", None),
    ],
)
def test_every_endpoint_needs_a_session(method: str, path: str, body: Any) -> None:
    response = call(method, path, body=body)
    assert response["statusCode"] == 401
    assert error_code(response) == "unauthenticated"


def test_orders_are_not_listed_under_a_shop_id_from_the_url(seller: Seller, other_seller: Seller) -> None:
    add_order(other_seller, "DH-THEIRS", [{"product_id": add_product(other_seller)["product_id"]}])
    response = call("GET", "/api/seller/orders", query={"shop_id": other_seller.shop_id}, cookie=seller.cookie)
    assert response["statusCode"] == 200
    assert json_body(response) == {"items": []}
