"""Endpoints 7, 8, 28 and 29 (C2e): `in_use`, editing and deleting a product."""

from __future__ import annotations

from typing import Any

import pytest

from app import db
from tests.catalog_helpers import add_order, add_product, new_image
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.seller_helpers import Seller, call

ULID_ABSENT = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"


def patch(seller: Seller, product_id: str, body: Any) -> dict[str, Any]:
    return call("PATCH", f"/api/seller/products/{product_id}", body=body, cookie=seller.cookie)


def delete(seller: Seller, product_id: str) -> dict[str, Any]:
    return call("DELETE", f"/api/seller/products/{product_id}", cookie=seller.cookie)


def listed(seller: Seller) -> list[dict[str, Any]]:
    response = call("GET", "/api/seller/products", cookie=seller.cookie)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("product_list", body)
    items: list[dict[str, Any]] = body["items"]
    return items


def row_of(seller: Seller, product_id: str) -> dict[str, Any] | None:
    return db.get_item("products", {"shop_id": seller.shop_id, "product_id": product_id})


# ---------------------------------------------------------------------------------------------- in_use


def test_a_new_product_is_not_in_use(seller: Seller) -> None:
    product = add_product(seller)
    assert product["in_use"] is False
    assert_matches_schema("product", product)


def test_in_use_follows_the_orders(seller: Seller) -> None:
    cup = add_product(seller, "Cốc")
    plate = add_product(seller, "Đĩa")
    add_order(seller, "DH-USE001", [{"product_id": cup["product_id"]}])
    assert {p["name"]: p["in_use"] for p in listed(seller)} == {"Cốc": True, "Đĩa": False}
    assert call("DELETE", "/api/seller/orders/DH-USE001", cookie=seller.cookie)["statusCode"] == 204
    assert {p["name"]: p["in_use"] for p in listed(seller)} == {"Cốc": False, "Đĩa": False}
    assert plate["in_use"] is False


def test_a_list_of_twenty_products_queries_orders_once(seller: Seller, monkeypatch: pytest.MonkeyPatch) -> None:
    products = [add_product(seller, f"Món {n}") for n in range(20)]
    add_order(seller, "DH-USE002", [{"product_id": products[0]["product_id"]}])
    add_order(
        seller, "DH-USE003", [{"product_id": products[1]["product_id"]}, {"product_id": products[2]["product_id"]}]
    )
    queried: list[str] = []
    real = db.table

    class Spy:
        def __init__(self, name: Any) -> None:
            self.name = name
            self.inner = real(name)

        def query(self, **kwargs: Any) -> Any:
            queried.append(self.name)
            return self.inner.query(**kwargs)

        def __getattr__(self, attribute: str) -> Any:
            return getattr(self.inner, attribute)

    monkeypatch.setattr(db, "table", lambda name: Spy(name))
    items = listed(seller)
    assert len(items) == 20
    assert queried.count("orders") == 1
    assert sum(p["in_use"] for p in items) == 3


def test_in_use_ignores_another_shops_orders(seller: Seller, other_seller: Seller) -> None:
    mine = add_product(seller, "Của A")
    theirs = add_product(other_seller, "Của B")
    add_order(other_seller, "DH-USE004", [{"product_id": theirs["product_id"]}])
    assert [p["in_use"] for p in listed(seller)] == [False]
    assert mine["in_use"] is False


# ---------------------------------------------------------------------------------------------- PATCH


def test_an_unused_product_can_be_renamed_repriced_and_given_new_images(seller: Seller) -> None:
    product = add_product(seller, "Cũ", 100_000)
    new = [new_image(seller), new_image(seller)]
    response = patch(seller, product["product_id"], {"name": "  Mới  ", "price_vnd": 150_000, "image_ids": new})
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("product", body)
    assert (body["name"], body["price_vnd"], body["in_use"]) == ("Mới", 150_000, False)
    assert [image["image_id"] for image in body["images"]] == new
    assert body["created_at"] == product["created_at"]
    row = row_of(seller, product["product_id"])
    assert row is not None
    assert row["image_ids"] == new
    assert row["image_keys"] == [f"references/{seller.shop_id}/{image}.jpg" for image in new]


def test_only_the_fields_sent_change(seller: Seller) -> None:
    product = add_product(seller, "Cốc", 100_000)
    body = json_body(patch(seller, product["product_id"], {"price_vnd": 120_000}))
    assert (body["name"], body["price_vnd"]) == ("Cốc", 120_000)
    assert [i["image_id"] for i in body["images"]] == [i["image_id"] for i in product["images"]]
    assert json_body(patch(seller, product["product_id"], {"name": "Chén"}))["price_vnd"] == 120_000


def test_a_product_in_use_is_409_and_the_row_does_not_change(seller: Seller) -> None:
    product = add_product(seller, "Cốc", 100_000)
    add_order(seller, "DH-USE005", [{"product_id": product["product_id"]}])
    before = row_of(seller, product["product_id"])
    response = patch(seller, product["product_id"], {"name": "Khác", "price_vnd": 1})
    assert response["statusCode"] == 409
    assert error_code(response) == "product_in_use"
    assert_matches_schema("api_error_response", json_body(response))
    assert row_of(seller, product["product_id"]) == before


def test_another_shop_cannot_edit_a_product(seller: Seller, other_seller: Seller) -> None:
    product = add_product(seller, "Của A", 100_000)
    before = row_of(seller, product["product_id"])
    response = patch(other_seller, product["product_id"], {"name": "Cướp"})
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"
    assert row_of(seller, product["product_id"]) == before
    assert row_of(other_seller, product["product_id"]) is None


@pytest.mark.parametrize("product_id", [ULID_ABSENT, "not-a-ulid"])
def test_a_product_that_does_not_exist_is_404(seller: Seller, product_id: str) -> None:
    for response in (patch(seller, product_id, {"name": "X"}), delete(seller, product_id)):
        assert response["statusCode"] == 404
        assert error_code(response) == "product_not_found"
        assert_matches_schema("api_error_response", json_body(response))


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": None},
        {"price_vnd": 0},
        {"price_vnd": None},
        {"image_ids": []},
        {"image_ids": None},
        {"shop_id": "k7m4q2xa"},
        {"name": "A", "is_sample": True},
    ],
)
def test_a_bad_patch_body_is_400_and_changes_nothing(seller: Seller, body: dict[str, Any]) -> None:
    product = add_product(seller, "Cốc", 100_000)
    before = row_of(seller, product["product_id"])
    response = patch(seller, product["product_id"], body)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert row_of(seller, product["product_id"]) == before


def test_images_that_were_never_uploaded_are_400(seller: Seller) -> None:
    product = add_product(seller)
    before = row_of(seller, product["product_id"])
    response = patch(seller, product["product_id"], {"image_ids": [ULID_ABSENT]})
    assert response["statusCode"] == 400
    assert [f["field"] for f in json_body(response)["error"]["details"]["fields"]] == ["image_ids.0"]
    assert row_of(seller, product["product_id"]) == before


def test_an_image_of_another_shop_cannot_be_used(seller: Seller, other_seller: Seller) -> None:
    product = add_product(seller)
    theirs = new_image(other_seller)
    assert patch(seller, product["product_id"], {"image_ids": [theirs]})["statusCode"] == 400


def test_patch_needs_a_session() -> None:
    response = call("PATCH", f"/api/seller/products/{ULID_ABSENT}", body={"name": "X"})
    assert response["statusCode"] == 401
    assert call("DELETE", f"/api/seller/products/{ULID_ABSENT}")["statusCode"] == 401


# --------------------------------------------------------------------------------------------- DELETE


def test_an_unused_product_can_be_deleted(seller: Seller) -> None:
    product = add_product(seller)
    response = delete(seller, product["product_id"])
    assert response["statusCode"] == 204
    assert response["body"] in ("", None)
    assert row_of(seller, product["product_id"]) is None
    assert listed(seller) == []
    assert delete(seller, product["product_id"])["statusCode"] == 404


def test_deleting_a_product_keeps_its_images_on_s3(seller: Seller) -> None:
    import boto3

    from app.config import get_settings

    product = add_product(seller)
    image_id = product["images"][0]["image_id"]
    delete(seller, product["product_id"])
    s3 = boto3.client("s3", region_name=get_settings().aws_region)
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket=get_settings().media_bucket).get("Contents", [])]
    assert f"references/{seller.shop_id}/{image_id}.jpg" in keys


def test_a_product_in_use_cannot_be_deleted(seller: Seller) -> None:
    product = add_product(seller)
    add_order(seller, "DH-USE006", [{"product_id": product["product_id"]}])
    response = delete(seller, product["product_id"])
    assert response["statusCode"] == 409
    assert error_code(response) == "product_in_use"
    assert row_of(seller, product["product_id"]) is not None


def test_another_shop_cannot_delete_a_product(seller: Seller, other_seller: Seller) -> None:
    product = add_product(seller)
    response = delete(other_seller, product["product_id"])
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"
    assert row_of(seller, product["product_id"]) is not None


def test_a_product_can_be_deleted_once_its_order_is_gone(seller: Seller) -> None:
    product = add_product(seller)
    add_order(seller, "DH-USE007", [{"product_id": product["product_id"]}])
    assert delete(seller, product["product_id"])["statusCode"] == 409
    call("DELETE", "/api/seller/orders/DH-USE007", cookie=seller.cookie)
    assert delete(seller, product["product_id"])["statusCode"] == 204


# ------------------------------------------------------------- order of the errors, S3 look-ups


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"price_vnd": 0}])
def test_a_missing_product_with_a_bad_body_is_404(seller: Seller, body: dict[str, Any]) -> None:
    response = patch(seller, ULID_ABSENT, body)
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"price_vnd": 0}])
def test_another_shops_product_with_a_bad_body_is_404(
    seller: Seller, other_seller: Seller, body: dict[str, Any]
) -> None:
    product = add_product(seller, "A")
    response = patch(other_seller, product["product_id"], body)
    assert response["statusCode"] == 404
    assert error_code(response) == "product_not_found"


@pytest.mark.parametrize("body", [{}, {"name": ""}, {"price_vnd": 0}])
def test_a_product_in_use_with_a_bad_body_is_409(seller: Seller, body: dict[str, Any]) -> None:
    product = add_product(seller, "A")
    add_order(seller, "DH-USE006", [{"product_id": product["product_id"]}])
    response = patch(seller, product["product_id"], body)
    assert response["statusCode"] == 409
    assert error_code(response) == "product_in_use"


def _count_heads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from app import media

    keys: list[str] = []
    real = media.head

    def counting(key: str) -> Any:
        keys.append(key)
        return real(key)

    monkeypatch.setattr(media, "head", counting)
    return keys


def test_renaming_with_the_same_images_does_not_call_head_object(
    seller: Seller, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = add_product(seller, "Cu")
    same = [image["image_id"] for image in product["images"]]
    keys = _count_heads(monkeypatch)
    response = patch(seller, product["product_id"], {"name": "Moi", "image_ids": same})
    assert response["statusCode"] == 200
    assert keys == []
    row = row_of(seller, product["product_id"])
    assert row is not None
    assert row["image_ids"] == same
    assert row["image_keys"] == [f"references/{seller.shop_id}/{image}.jpg" for image in same]


def test_only_the_new_images_are_looked_up(seller: Seller, monkeypatch: pytest.MonkeyPatch) -> None:
    product = add_product(seller, "Cu")
    kept = product["images"][0]["image_id"]
    added = new_image(seller)
    keys = _count_heads(monkeypatch)
    response = patch(seller, product["product_id"], {"image_ids": [kept, added]})
    assert response["statusCode"] == 200
    assert keys == [f"references/{seller.shop_id}/{added}.jpg"]
