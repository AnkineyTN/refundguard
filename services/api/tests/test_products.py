"""Endpoints 6 to 8 (api.md section 5): reference images, products with a price, and the product list. moto only."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from app import db
from tests.catalog_helpers import PRICE, add_product, new_image, put_image
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, call, make_seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")


@pytest.fixture
def seller() -> Seller:
    return make_seller()


@pytest.fixture
def other_seller() -> Seller:
    return make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")


def create(seller: Seller, **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"name": "Cốc gốm", "price_vnd": PRICE, "image_ids": [new_image(seller)]}
    body.update(changes)
    return call("POST", "/api/seller/products", body=body, cookie=seller.cookie)


# --------------------------------------------------------------------------------- 6: product images


def test_image_upload_is_a_presigned_put_for_this_shops_reference_key(seller: Seller) -> None:
    response = call("POST", "/api/seller/product-images", cookie=seller.cookie)
    assert response["statusCode"] == 201
    body = json_body(response)
    assert_matches_schema("product_image_upload", body)
    assert body["content_type"] == "image/jpeg"
    url = urlparse(body["upload_url"])
    assert url.path == f"/references/{seller.shop_id}/{body['image_id']}.jpg"
    query = parse_qs(url.query)
    assert "content-type" in query["X-Amz-SignedHeaders"][0].split(";")  # the type is part of the signature
    assert query["X-Amz-Expires"] == ["900"]
    assert body["expires_at"].endswith("Z")


def test_image_ids_are_ulids_and_never_repeat(seller: Seller) -> None:
    seen = {json_body(call("POST", "/api/seller/product-images", cookie=seller.cookie))["image_id"] for _ in range(5)}
    assert len(seen) == 5


def test_the_upload_expiry_is_15_minutes_from_now(seller: Seller, fake_clock: FakeClock) -> None:
    body = json_body(call("POST", "/api/seller/product-images", cookie=seller.cookie))
    # The wire form of a datetime is the Pydantic one (`...:00Z`, no milliseconds); both are valid `date-time`.
    assert body["expires_at"] in {"2026-11-29T08:15:00Z", "2026-11-29T08:15:00.000Z"}


def test_image_upload_needs_a_session() -> None:
    response = call("POST", "/api/seller/product-images")
    assert response["statusCode"] == 401
    assert error_code(response) == "unauthenticated"


# ------------------------------------------------------------------------------------ 7: new product


def test_create_product_saves_name_price_and_image_keys(seller: Seller) -> None:
    image_ids = [new_image(seller), new_image(seller)]
    response = create(seller, name="  Cốc gốm men lam ", price_vnd=180_000, image_ids=image_ids)
    assert response["statusCode"] == 201
    body = json_body(response)
    assert_matches_schema("product", body)
    assert body["name"] == "Cốc gốm men lam"  # trimmed
    assert body["price_vnd"] == 180_000
    assert body["is_sample"] is False
    assert [image["image_id"] for image in body["images"]] == image_ids
    row = db.get_item("products", {"shop_id": seller.shop_id, "product_id": body["product_id"]})
    assert row is not None
    assert row["image_ids"] == image_ids
    assert row["image_keys"] == [f"references/{seller.shop_id}/{image_id}.jpg" for image_id in image_ids]
    assert row["price_vnd"] == 180_000 and row["is_sample"] is False


def test_the_product_images_are_presigned_get_urls_of_15_minutes(seller: Seller) -> None:
    body = json_body(create(seller))
    url = urlparse(body["images"][0]["url"])
    assert url.path == f"/references/{seller.shop_id}/{body['images'][0]['image_id']}.jpg"
    assert parse_qs(url.query)["X-Amz-Expires"] == ["900"]


@pytest.mark.parametrize("count", [1, 3])
def test_a_product_has_one_to_three_images(seller: Seller, count: int) -> None:
    response = create(seller, image_ids=[new_image(seller) for _ in range(count)])
    assert response["statusCode"] == 201
    assert len(json_body(response)["images"]) == count


def test_price_is_required(seller: Seller) -> None:
    body = {"name": "Cốc", "image_ids": [new_image(seller)]}
    response = call("POST", "/api/seller/products", body=body, cookie=seller.cookie)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert json_body(response)["error"]["details"]["fields"][0]["field"] == "price_vnd"


@pytest.mark.parametrize("price", [0, -1, 1_000_000_001, "250000", 1.5, None])
def test_a_bad_price_is_400(seller: Seller, price: Any) -> None:
    response = create(seller, price_vnd=price)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"


def test_a_blank_name_is_400(seller: Seller) -> None:
    response = create(seller, name="    ")
    assert response["statusCode"] == 400
    assert json_body(response)["error"]["details"]["fields"] == [
        {"field": "name", "message_vi": "Thiếu thông tin này."}
    ]


def test_no_images_or_four_images_is_400(seller: Seller) -> None:
    assert create(seller, image_ids=[])["statusCode"] == 400
    assert create(seller, image_ids=[new_image(seller) for _ in range(4)])["statusCode"] == 400


def test_an_image_that_was_never_uploaded_is_400_and_nothing_is_saved(seller: Seller) -> None:
    uploaded = new_image(seller)
    never = json_body(call("POST", "/api/seller/product-images", cookie=seller.cookie))["image_id"]
    response = create(seller, image_ids=[uploaded, never])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert_matches_schema("api_error_response", json_body(response))
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["image_ids.1"]
    assert db.table("products").scan()["Items"] == []


def test_an_image_that_is_not_a_jpeg_is_400(seller: Seller) -> None:
    image_id = json_body(call("POST", "/api/seller/product-images", cookie=seller.cookie))["image_id"]
    put_image(seller.shop_id, image_id, content_type="image/png")
    response = create(seller, image_ids=[image_id])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"


def test_an_image_of_another_shop_cannot_be_used(seller: Seller, other_seller: Seller) -> None:
    theirs = new_image(other_seller)
    response = create(seller, image_ids=[theirs])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert db.table("products").scan()["Items"] == []


def test_the_same_image_twice_is_400(seller: Seller) -> None:
    image_id = new_image(seller)
    response = create(seller, image_ids=[image_id, image_id])
    assert response["statusCode"] == 400
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["image_ids.1"]


def test_the_body_cannot_name_a_shop(seller: Seller, other_seller: Seller) -> None:
    response = create(seller, shop_id=other_seller.shop_id)
    assert response["statusCode"] == 400  # unknown field: the shop only ever comes from the cookie
    assert db.table("products").scan()["Items"] == []


def test_create_product_needs_a_session() -> None:
    body = {"name": "Cốc", "price_vnd": PRICE, "image_ids": ["01KB2Y3J6Q8W4N5T7V9XAC0DEF"]}
    response = call("POST", "/api/seller/products", body=body)
    assert response["statusCode"] == 401


def test_a_product_is_written_under_the_sellers_own_shop(seller: Seller, other_seller: Seller) -> None:
    product_id = json_body(create(seller))["product_id"]
    assert db.get_item("products", {"shop_id": seller.shop_id, "product_id": product_id}) is not None
    assert db.get_item("products", {"shop_id": other_seller.shop_id, "product_id": product_id}) is None


# ------------------------------------------------------------------------------------ 8: product list


def test_the_list_is_newest_first_and_matches_the_contract(seller: Seller, fake_clock: FakeClock) -> None:
    names = ["Cốc A", "Cốc B", "Cốc C"]
    for name in names:
        add_product(seller, name)
        fake_clock.advance(5)
    response = call("GET", "/api/seller/products", cookie=seller.cookie)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("product_list", body)
    assert [product["name"] for product in body["items"]] == ["Cốc C", "Cốc B", "Cốc A"]


def test_an_empty_shop_has_an_empty_list(seller: Seller) -> None:
    assert json_body(call("GET", "/api/seller/products", cookie=seller.cookie)) == {"items": []}


def test_a_shop_sees_only_its_own_products(seller: Seller, other_seller: Seller) -> None:
    add_product(seller, "Của A")
    add_product(other_seller, "Của B")
    mine = json_body(call("GET", "/api/seller/products", cookie=seller.cookie))["items"]
    theirs = json_body(call("GET", "/api/seller/products", cookie=other_seller.cookie))["items"]
    assert [product["name"] for product in mine] == ["Của A"]
    assert [product["name"] for product in theirs] == ["Của B"]
    assert "Của B" not in call("GET", "/api/seller/products", cookie=seller.cookie)["body"]


def test_the_list_needs_a_session() -> None:
    assert call("GET", "/api/seller/products")["statusCode"] == 401


def test_the_list_gives_every_product_fresh_signed_urls(seller: Seller) -> None:
    add_product(seller, images=3)
    product = json_body(call("GET", "/api/seller/products", cookie=seller.cookie))["items"][0]
    assert len(product["images"]) == 3
    for image in product["images"]:
        assert f"/references/{seller.shop_id}/{image['image_id']}.jpg" in image["url"]
        assert "X-Amz-Signature=" in image["url"]


def test_no_flow_logs_a_signed_url_or_a_phone_number(seller: Seller, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="app"), caplog.at_level(logging.DEBUG):
        upload = json_body(call("POST", "/api/seller/product-images", cookie=seller.cookie))
        create(seller, price_vnd=0)  # 400
        created = create(seller)
        call("GET", "/api/seller/products", cookie=seller.cookie)
    text = caplog.text
    assert "X-Amz-Signature" not in text and upload["upload_url"] not in text
    assert seller.phone not in text
    assert json_body(created)["images"][0]["url"] not in text
