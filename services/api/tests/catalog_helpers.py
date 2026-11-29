"""Helpers for the product, order and lookup tests: call the endpoints, put objects in moto, write rows.

They need the `tables`, `session_key` and `media_bucket` fixtures (and `fake_clock` where a test moves time).
"""

from __future__ import annotations

from typing import Any

import boto3

from app import clock, db, ids
from app.config import get_settings
from app.main import handler
from tests.events import api_event, json_body
from tests.seller_helpers import Seller, call

BEER_CUP = "Cốc gốm men lam"
PRICE = 250_000


def put_image(shop_id: str, image_id: str, *, content_type: str = "image/jpeg") -> str:
    """Store a (fake) image where the seller's upload would put it, and return its S3 key."""
    key = f"references/{shop_id}/{image_id}.jpg"
    s3 = boto3.client("s3", region_name=get_settings().aws_region)
    s3.put_object(Bucket=get_settings().media_bucket, Key=key, Body=b"\xff\xd8jpeg", ContentType=content_type)
    return key


def new_image(seller: Seller) -> str:
    """Endpoint 6 and the upload: an `image_id` whose JPEG is on S3."""
    response = call("POST", "/api/seller/product-images", cookie=seller.cookie)
    assert response["statusCode"] == 201, response["body"]
    image_id: str = json_body(response)["image_id"]
    put_image(seller.shop_id, image_id)
    return image_id


def add_product(
    seller: Seller, name: str = BEER_CUP, price_vnd: int = PRICE, *, images: int = 1, sample: bool = False
) -> dict[str, Any]:
    """Endpoint 7. With `sample=True` the row is then marked `is_sample` (C5 does that when it loads sample data)."""
    body = {"name": name, "price_vnd": price_vnd, "image_ids": [new_image(seller) for _ in range(images)]}
    response = call("POST", "/api/seller/products", body=body, cookie=seller.cookie)
    assert response["statusCode"] == 201, response["body"]
    product: dict[str, Any] = json_body(response)
    if sample:
        db.table("products").update_item(
            Key={"shop_id": seller.shop_id, "product_id": product["product_id"]},
            UpdateExpression="SET is_sample = :yes",
            ExpressionAttributeValues={":yes": True},
        )
        product["is_sample"] = True
    return product


def add_order(seller: Seller, order_code: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Endpoint 10."""
    response = call("POST", "/api/seller/orders", body={"order_code": order_code, "items": items}, cookie=seller.cookie)
    assert response["statusCode"] == 201, response["body"]
    order: dict[str, Any] = json_body(response)
    return order


def lock_line(shop_id: str, order_code: str, item_id: str, request_id: str) -> None:
    """What C2c does when a buyer sends a request: `active_requests.<item_id> = request_id` on the order."""
    db.table("orders").update_item(
        Key={"shop_id": shop_id, "order_code": order_code},
        UpdateExpression="SET active_requests.#i = :rid",
        ExpressionAttributeNames={"#i": item_id},
        ExpressionAttributeValues={":rid": request_id},
    )


def put_request(
    shop_id: str, request_id: str, *, status: str, labels: dict[str, str | None], order_code: str = "X"
) -> None:
    """A minimal `requests` row (data.md): the status and, per `item_id`, the label of that line."""
    db.table("requests").put_item(
        Item={
            "shop_id": shop_id,
            "request_id": request_id,
            "order_code": order_code,
            "status": status,
            "items": [{"item_id": item_id, "label": label} for item_id, label in labels.items()],
            "created_at": clock.iso_utc(clock.now()),
        }
    )


def new_request_id() -> str:
    return ids.new_ulid(int(clock.now().timestamp() * 1000))


def lookup(shop_id: str, order_code: str, **event: Any) -> dict[str, Any]:
    """Endpoint 19 through the handler. `event` goes to `api_event` (for example `viewer_address=`)."""
    return handler(
        api_event("POST", f"/api/buyer/shops/{shop_id}/order-lookup", body={"order_code": order_code}, **event), None
    )
