"""Endpoint 19 (api.md section 6, "Tra mã đơn"): the buyer's order lookup and its IP lock. moto only."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import parse_qs, urlparse

import boto3
import pytest

from app import db, lookup_guard, orders
from app.main import handler
from tests.catalog_helpers import add_order, add_product, lock_line, lookup, new_request_id
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, keyed_hash, make_seller


def lookup_counters() -> list[dict[str, Any]]:
    """The `lookup_fail#` counters only: creating a product also takes a place in the daily `images#` counter (C4)."""
    items = db.table("counters").scan()["Items"]
    return [item for item in items if str(item["counter_key"]).startswith("lookup_fail#")]


pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

VIEWER = "203.0.113.9:4711"


@pytest.fixture
def seller() -> Seller:
    return make_seller()


@pytest.fixture
def other_seller() -> Seller:
    return make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")


@pytest.fixture
def order(seller: Seller) -> dict[str, Any]:
    cup = add_product(seller, "Cốc gốm men lam", 120_000, images=2)
    plate = add_product(seller, "Đĩa", 80_000)
    bowl = add_product(seller, "Tô", 60_000)
    items = [
        {"product_id": cup["product_id"], "quantity": 2},
        {"product_id": plate["product_id"]},
        {"product_id": bowl["product_id"], "quantity": 3},
    ]
    created = add_order(seller, "DH-7K2Q9M", items)
    created["products"] = {"cup": cup, "plate": plate, "bowl": bowl}
    return created


def wrong(shop_id: str, times: int, *, viewer: str = VIEWER, code: str = "DH-NOPE00") -> None:
    for _ in range(times):
        assert lookup(shop_id, code, viewer_address=viewer)["statusCode"] == 404


# ----------------------------------------------------------------------------------------- the answer


def test_the_lookup_returns_every_line_in_order(seller: Seller, order: dict[str, Any]) -> None:
    response = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("order_lookup_result", body)
    assert body["order_code"] == "DH-7K2Q9M"
    assert [(i["item_id"], i["product_name"], i["price_vnd"], i["quantity"]) for i in body["items"]] == [
        ("i1", "Cốc gốm men lam", 120_000, 2),
        ("i2", "Đĩa", 80_000, 1),
        ("i3", "Tô", 60_000, 3),
    ]
    assert [i["has_active_request"] for i in body["items"]] == [False, False, False]
    assert [len(i["images"]) for i in body["items"]] == [2, 1, 1]


def _replace_items(shop_id: str, items: list[dict[str, Any]]) -> None:
    db.table("orders").update_item(
        Key={"shop_id": shop_id, "order_code": "DH-7K2Q9M"},
        UpdateExpression="SET #items = :items",
        ExpressionAttributeNames={"#items": "items"},
        ExpressionAttributeValues={":items": items},
    )


def test_a_line_row_from_before_quantities_is_read_as_one(seller: Seller, order: dict[str, Any]) -> None:
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-7K2Q9M"})
    assert row is not None
    _replace_items(seller.shop_id, [{k: v for k, v in item.items() if k != "quantity"} for item in row["items"]])
    body = json_body(lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER))
    assert_matches_schema("order_lookup_result", body)
    assert [i["quantity"] for i in body["items"]] == [1, 1, 1]


def test_an_old_order_with_two_lines_of_one_product_is_still_read(seller: Seller, order: dict[str, Any]) -> None:
    row = db.get_item("orders", {"shop_id": seller.shop_id, "order_code": "DH-7K2Q9M"})
    assert row is not None
    first = {k: v for k, v in row["items"][0].items() if k != "quantity"}
    _replace_items(seller.shop_id, [first, {**first, "item_id": "i2"}])
    body = json_body(lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER))
    assert_matches_schema("order_lookup_result", body)
    assert [(i["item_id"], i["quantity"]) for i in body["items"]] == [("i1", 1), ("i2", 1)]


def test_the_images_are_presigned_get_urls_of_15_minutes(seller: Seller, order: dict[str, Any]) -> None:
    body = json_body(lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER))
    cup_images = order["products"]["cup"]["images"]
    for image, expected in zip(body["items"][0]["images"], cup_images, strict=True):
        url = urlparse(image["url"])
        assert url.path == f"/references/{seller.shop_id}/{expected['image_id']}.jpg"
        assert parse_qs(url.query)["X-Amz-Expires"] == ["900"]
    assert set(body["items"][0]) == {
        "item_id",
        "product_id",
        "product_name",
        "price_vnd",
        "quantity",
        "images",
        "has_active_request",
    }


def test_the_code_is_normalized_before_it_is_looked_up(seller: Seller, order: dict[str, Any]) -> None:
    for raw in ("dh-7k2q9m", "  DH-7K2Q9M\n", "dh - 7k2q9m", "d h-7k2 q9m"):
        response = lookup(seller.shop_id, raw, viewer_address=VIEWER)
        assert response["statusCode"] == 200, raw
        assert json_body(response)["order_code"] == "DH-7K2Q9M"


def test_a_locked_line_is_marked_by_item_id_not_by_product(seller: Seller, order: dict[str, Any]) -> None:
    lock_line(seller.shop_id, "DH-7K2Q9M", "i2", new_request_id())
    body = json_body(lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER))
    assert_matches_schema("order_lookup_result", body)
    assert [(i["item_id"], i["has_active_request"]) for i in body["items"]] == [
        ("i1", False),
        ("i2", True),  # every line has a lock of its own
        ("i3", False),
    ]


def test_when_every_line_has_a_request_the_answer_is_409_request_exists(seller: Seller, order: dict[str, Any]) -> None:
    for item_id in ("i1", "i2"):
        lock_line(seller.shop_id, "DH-7K2Q9M", item_id, new_request_id())
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 200  # i3 is still free
    lock_line(seller.shop_id, "DH-7K2Q9M", "i3", new_request_id())
    response = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
    assert response["statusCode"] == 409
    assert error_code(response) == "request_exists"
    assert_matches_schema("api_error_response", json_body(response))
    assert json_body(response)["error"]["message_vi"] == "Đơn này đã gửi yêu cầu."


def test_a_409_does_not_count_against_the_ip(seller: Seller, order: dict[str, Any]) -> None:
    for item_id in ("i1", "i2", "i3"):
        lock_line(seller.shop_id, "DH-7K2Q9M", item_id, new_request_id())
    for _ in range(8):
        assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 409


def test_a_one_line_order_with_a_request_is_409(seller: Seller) -> None:
    cup = add_product(seller)
    add_order(seller, "DH-ONE001", [{"product_id": cup["product_id"]}])
    lock_line(seller.shop_id, "DH-ONE001", "i1", new_request_id())
    assert error_code(lookup(seller.shop_id, "DH-ONE001", viewer_address=VIEWER)) == "request_exists"


def test_the_products_images_are_read_with_one_batch_get(
    seller: Seller, order: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, int]] = []
    real = db.batch_get

    def spy(name: Any, keys: Any) -> Any:
        calls.append((name, len(keys)))
        return real(name, keys)

    monkeypatch.setattr(db, "batch_get", spy)
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 200
    assert calls == [("products", 3)]  # 3 lines, 3 products, one call


def test_the_order_of_another_shop_is_not_found(seller: Seller, other_seller: Seller, order: dict[str, Any]) -> None:
    response = lookup(other_seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
    assert response["statusCode"] == 404
    assert error_code(response) == "order_not_found"


def test_two_shops_with_one_code_each_get_their_own_order(seller: Seller, other_seller: Seller) -> None:
    mine = add_product(seller, "Của A")
    theirs = add_product(other_seller, "Của B")
    add_order(seller, "DH-BOTH01", [{"product_id": mine["product_id"]}])
    add_order(other_seller, "DH-BOTH01", [{"product_id": theirs["product_id"]}])
    assert json_body(lookup(seller.shop_id, "DH-BOTH01", viewer_address=VIEWER))["items"][0]["product_name"] == "Của A"
    assert (
        json_body(lookup(other_seller.shop_id, "DH-BOTH01", viewer_address=VIEWER))["items"][0]["product_name"]
        == "Của B"
    )


# ------------------------------------------------------------------------- wrong codes: no model call


@pytest.mark.parametrize(
    "code", ["DH-NOPE00", "x", "dh-7k2q9m-extra", "ab", "đơn hàng", "'; DROP TABLE orders; --", "A" * 40]
)
def test_a_wrong_code_is_404_and_calls_no_model(
    seller: Seller, order: dict[str, Any], monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """No AI function is reached, whichever runtime is set: only DynamoDB, SSM and S3 are ever built."""
    monkeypatch.setenv("AI_RUNTIME", "lambda")
    monkeypatch.setenv("AI_FUNCTION_NAME", "tk-test-ai")
    services: list[str] = []
    real: Any = boto3.client

    def watching(service: str, *args: Any, **kwargs: Any) -> Any:
        services.append(service)
        return real(service, *args, **kwargs)

    monkeypatch.setattr(boto3, "client", watching)
    response = lookup(seller.shop_id, code, viewer_address=VIEWER)
    assert response["statusCode"] == 404
    assert error_code(response) == "order_not_found"
    assert_matches_schema("api_error_response", json_body(response))
    assert not {"lambda", "bedrock-agentcore", "bedrock-runtime"} & set(services)


def test_a_code_that_cannot_exist_does_not_read_the_orders_table(
    seller: Seller, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    real = db.get_item

    def spy(name: Any, key: Any, **kwargs: Any) -> Any:
        asked.append(name)
        return real(name, key, **kwargs)

    monkeypatch.setattr(db, "get_item", spy)
    assert lookup(seller.shop_id, "ab", viewer_address=VIEWER)["statusCode"] == 404
    assert "orders" not in asked  # the order is not read


def test_a_locked_lookup_does_not_read_the_orders_table(
    seller: Seller, order: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    wrong(seller.shop_id, 5)
    monkeypatch.setattr(db, "get_item", lambda *a, **k: pytest.fail("no table may be read once locked"))
    monkeypatch.setattr(db, "batch_get", lambda *a, **k: pytest.fail("no table may be read once locked"))
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 429


def test_a_malformed_shop_id_is_order_not_found_and_counts_one_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "get_item", lambda *a, **k: pytest.fail("no table may be read for an id that cannot exist"))
    response = lookup("K7M4Q2X0", "DH-7K2Q9M", viewer_address=VIEWER)
    assert response["statusCode"] == 404
    assert error_code(response) == "order_not_found"  # `shop_not_found` belongs to endpoint 18
    assert_matches_schema("api_error_response", json_body(response))
    assert [item["count"] for item in lookup_counters()] == [1]


@pytest.mark.parametrize("body", [{}, {"order_code": ""}, {"order_code": "x" * 41}, {"order_code": 5}, {"code": "A"}])
def test_a_bad_body_is_400_and_counts_nothing(seller: Seller, body: dict[str, Any]) -> None:
    path = f"/api/buyer/shops/{seller.shop_id}/order-lookup"
    assert handler(api_event("POST", path, body=body, viewer_address=VIEWER), None)["statusCode"] == 400
    assert lookup_counters() == []


# ------------------------------------------------------------------------------------------ the lock


def test_five_wrong_codes_are_404_and_the_sixth_lookup_is_locked(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 5)
    response = lookup(seller.shop_id, "DH-NOPE00", viewer_address=VIEWER)
    assert response["statusCode"] == 429
    assert error_code(response) == "lookup_locked"
    assert_matches_schema("api_error_response", json_body(response))
    assert 0 < json_body(response)["error"]["details"]["retry_after_s"] <= 600


def test_a_locked_ip_is_refused_even_with_the_right_code(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 5)
    response = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
    assert response["statusCode"] == 429
    assert error_code(response) == "lookup_locked"
    assert "DH-7K2Q9M" not in response["body"]


def test_four_wrong_codes_and_a_right_one_do_not_lock(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 4)
    for _ in range(5):
        assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 200  # right codes are free
    assert lookup(seller.shop_id, "DH-NOPE00", viewer_address=VIEWER)["statusCode"] == 404  # the 5th wrong one
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 429


def test_the_lock_counts_across_shops(seller: Seller, other_seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 3)
    wrong(other_seller.shop_id, 2)
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 429


def test_the_lock_ends_with_the_ten_minute_window(seller: Seller, order: dict[str, Any], fake_clock: FakeClock) -> None:
    fake_clock.advance(120)  # 2 minutes into the window
    wrong(seller.shop_id, 5)
    locked = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
    assert json_body(locked)["error"]["details"]["retry_after_s"] == 480
    fake_clock.advance(479)
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 429
    fake_clock.advance(1)  # the next window starts
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 200
    wrong(seller.shop_id, 5)  # and it counts from zero again
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 429


def test_the_counter_item_has_the_key_and_ttl_of_data_md(
    seller: Seller, session_key: bytes, fake_clock: FakeClock
) -> None:
    wrong(seller.shop_id, 2)
    items = lookup_counters()
    assert len(items) == 1
    window = fake_clock.epoch_s // 600
    assert items[0]["counter_key"] == f"lookup_fail#{keyed_hash(session_key, '203.0.113.9')}#{window}"
    assert items[0]["count"] == 2
    assert items[0]["ttl"] == fake_clock.epoch_s + 1200


def test_the_counter_never_holds_the_ip(seller: Seller) -> None:
    wrong(seller.shop_id, 2, viewer="203.0.113.9:4711")
    wrong(seller.shop_id, 1, viewer="[2001:db8:1:2:3:4:5:6]:4711")
    text = str(lookup_counters())
    assert "203.0.113" not in text and "2001:db8" not in text


def test_other_ips_are_not_locked(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 5, viewer="203.0.113.9:1")
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address="203.0.113.10:1")["statusCode"] == 200
    assert (
        lookup(seller.shop_id, "DH-7K2Q9M", viewer_address="203.0.113.9:2")["statusCode"] == 429
    )  # a new port is the same IP


def test_two_ipv6_addresses_in_one_64_share_a_counter(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 3, viewer="[2001:db8:aaaa:bbbb::1]:443")
    wrong(seller.shop_id, 2, viewer="2001:db8:aaaa:bbbb:ffff:eeee:dddd:cccc:443")  # bare form, port last
    locked = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address="[2001:db8:aaaa:bbbb:1:2:3:4]:9999")
    assert locked["statusCode"] == 429
    assert len(lookup_counters()) == 1


def test_an_ipv6_in_another_64_is_a_different_client(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 5, viewer="[2001:db8:aaaa:bbbb::1]:443")
    other = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address="[2001:db8:aaaa:bbbc::1]:443")
    assert other["statusCode"] == 200


def test_an_ipv4_mapped_ipv6_address_counts_as_its_ipv4(seller: Seller, order: dict[str, Any]) -> None:
    wrong(seller.shop_id, 5, viewer="203.0.113.9:1")
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address="[::ffff:203.0.113.9]:1")["statusCode"] == 429


def test_without_the_viewer_header_the_source_ip_is_used(seller: Seller, order: dict[str, Any]) -> None:
    for _ in range(5):
        assert lookup(seller.shop_id, "DH-NOPE00", source_ip="198.51.100.7")["statusCode"] == 404
    assert lookup(seller.shop_id, "DH-7K2Q9M", source_ip="198.51.100.7")["statusCode"] == 429
    assert lookup(seller.shop_id, "DH-7K2Q9M", source_ip="198.51.100.8")["statusCode"] == 200


@pytest.mark.parametrize(
    ("ip", "bucket"),
    [
        ("203.0.113.9", "203.0.113.9"),
        ("2001:db8:aaaa:bbbb:1:2:3:4", "2001:db8:aaaa:bbbb::/64"),
        ("2001:db8:aaaa:bbbb:ffff:ffff:ffff:ffff", "2001:db8:aaaa:bbbb::/64"),
        ("::ffff:203.0.113.9", "203.0.113.9"),
        ("::1", "::/64"),
        (None, "unknown"),
        ("", "unknown"),
        ("not an ip", "unknown"),
    ],
)
def test_ip_bucket(ip: str | None, bucket: str) -> None:
    assert lookup_guard.ip_bucket(ip) == bucket


# ------------------------------------------------------------- lookups that overlap cannot get past the limit


def test_ten_lookups_at_once_get_five_404_and_five_429(
    seller: Seller, order: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The place is taken BEFORE the order is looked up, so ten lookups that all arrive while the first is still
    being answered cannot all get an answer: only five are, and the right code among the rest is not found out."""
    real = orders.find_order
    answers: list[dict[str, Any]] = []
    started = False

    def find(shop_id: str, code: str) -> Any:
        nonlocal started
        if not started:  # while lookup 1 is being answered, nine more arrive
            started = True
            for n in range(9):
                guess = "DH-7K2Q9M" if n == 7 else f"DH-GUESS{n}"
                answers.append(lookup(seller.shop_id, guess, viewer_address=VIEWER))
        return real(shop_id, code)

    monkeypatch.setattr(orders, "find_order", find)
    outer = lookup(seller.shop_id, "DH-GUESS9", viewer_address=VIEWER)
    codes = [outer["statusCode"], *(answer["statusCode"] for answer in answers)]
    assert sorted(codes) == [404] * 5 + [429] * 5
    assert answers[7]["statusCode"] == 429  # the right code sat in the burst, and was not found
    assert "DH-7K2Q9M" not in answers[7]["body"]
    assert [item["count"] for item in lookup_counters()] == [5]


def test_a_right_code_gives_its_place_back(seller: Seller, order: dict[str, Any]) -> None:
    assert lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)["statusCode"] == 200
    assert [item["count"] for item in lookup_counters()] == [0]


# -------------------------------------------------------------------------------------- privacy in logs


def test_no_lookup_logs_the_ip_the_code_or_a_signed_url(
    seller: Seller, order: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="app"), caplog.at_level(logging.DEBUG):
        lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
        wrong(seller.shop_id, 5)
        locked = lookup(seller.shop_id, "DH-7K2Q9M", viewer_address=VIEWER)
    text = caplog.text
    assert locked["statusCode"] == 429
    for private in ("203.0.113.9", "X-Amz-Signature", seller.phone):
        assert private not in text, private
