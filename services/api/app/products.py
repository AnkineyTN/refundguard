"""Products of a shop (docs/contracts/data.md `products`, api.md endpoints 6 to 8).

Every function takes the `shop_id` of the logged-in seller (from the cookie, see `session.require_seller`) and reads or
writes only that shop's rows: `products` has the shop as its partition key, so another shop's product is not
reachable by any `product_id`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import timedelta
from typing import Any

from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

from app import clock, db, ids, media
from app.errors import product_in_use, product_not_found, validation_failed
from app.schemas.generated import (
    ApiFieldError,
    Product,
    ProductCreateRequest,
    ProductImage,
    ProductImageUpload,
    ProductList,
    ProductUpdateRequest,
)

_MISSING_IMAGE_VI = "Ảnh này chưa được tải lên hoặc không phải ảnh JPEG."
_DUPLICATE_IMAGE_VI = "Ảnh này bị chọn hai lần."
_BLANK_VI = "Thiếu thông tin này."


def _now_ms() -> int:
    return int(clock.now().timestamp() * 1000)


def new_image_upload(shop_id: str) -> ProductImageUpload:
    """Endpoint 6: a new image id and a presigned `PUT` URL for `references/{shop_id}/{image_id}.jpg`."""
    image_id = ids.new_ulid(_now_ms())
    url = media.presign_put_jpeg(media.reference_key(shop_id, image_id))
    expires_at = clock.iso_utc(clock.now() + timedelta(seconds=media.UPLOAD_URL_TTL_S))
    return ProductImageUpload(image_id=image_id, upload_url=url, content_type="image/jpeg", expires_at=expires_at)


def _check_images(shop_id: str, image_ids: Sequence[str], known: dict[str, str] | None = None) -> list[str]:
    """The S3 keys of the images, after checking each: listed once, uploaded, and a JPEG.

    The key is built from the seller's own `shop_id`, so an image of another shop can never be found. Raises
    `400 validation_failed` naming the `image_ids.<n>` that is wrong. An id in `known` (image id to key, the images
    the product already has) is not looked up on S3 again.
    """
    problems: list[ApiFieldError] = []
    keys: list[str] = []
    seen: set[str] = set()
    for position, image_id in enumerate(image_ids):
        field = f"image_ids.{position}"
        if image_id in seen:
            problems.append(ApiFieldError(field=field, message_vi=_DUPLICATE_IMAGE_VI))
            continue
        seen.add(image_id)
        if known is not None and image_id in known:
            keys.append(known[image_id])
            continue
        key = media.reference_key(shop_id, image_id)
        found = media.head(key)
        if found is None or found.content_type != media.JPEG:
            problems.append(ApiFieldError(field=field, message_vi=_MISSING_IMAGE_VI))
        keys.append(key)
    if problems:
        raise validation_failed(problems)
    return keys


def create_product(shop_id: str, body: ProductCreateRequest) -> Product:
    """Endpoint 7: save a product with its price and 1 to 3 uploaded images."""
    name = body.name.strip()
    if not name:
        raise validation_failed([ApiFieldError(field="name", message_vi=_BLANK_VI)])
    image_keys = _check_images(shop_id, body.image_ids)
    item: dict[str, Any] = {
        "shop_id": shop_id,
        "product_id": ids.new_ulid(_now_ms()),
        "name": name,
        "price_vnd": body.price_vnd,
        "image_ids": list(body.image_ids),
        "image_keys": image_keys,
        "created_at": clock.iso_utc(clock.now()),
        "is_sample": False,
    }
    db.table("products").put_item(Item=item, ConditionExpression="attribute_not_exists(product_id)")
    return product_of(item)


def product_of(item: dict[str, Any], *, in_use: bool = False) -> Product:
    """The contract `Product` for a `products` row, with a fresh presigned GET URL for every image.

    `in_use` is not stored (data.md): the caller works it out from the orders and passes it in."""
    images = [
        ProductImage(image_id=image_id, url=media.presign_get(key))
        for image_id, key in zip(item["image_ids"], item["image_keys"], strict=True)
    ]
    return Product(
        product_id=item["product_id"],
        name=item["name"],
        price_vnd=item["price_vnd"],
        images=images,
        created_at=item["created_at"],
        is_sample=bool(item.get("is_sample", False)),
        in_use=in_use,
    )


def used_product_ids(shop_id: str) -> set[str]:
    """The ids of the products that appear in at least one order of the shop: one `Query` on `orders`."""
    rows = db.query_by_shop("orders", shop_id, attributes=["items"])
    return {item["product_id"] for row in rows for item in row.get("items", [])}


def list_products(shop_id: str) -> ProductList:
    """Endpoint 8: every product of the shop, newest first (a ULID sort key is in creation order)."""
    rows = db.query_by_shop("products", shop_id, newest_first=True)
    used = used_product_ids(shop_id) if rows else set()
    return ProductList(items=[product_of(row, in_use=row["product_id"] in used) for row in rows])


def editable_row(shop_id: str, product_id: str) -> dict[str, Any]:
    """The row of a product that this shop owns and that no order holds. `404 product_not_found` when the shop has no
    such product, `409 product_in_use` when an order lists it."""
    if not ids.is_ulid(product_id):
        raise product_not_found()  # such an id cannot exist, so DynamoDB is not asked
    row = get_many(shop_id, [product_id]).get(product_id)
    if row is None:
        raise product_not_found()
    if product_id in used_product_ids(shop_id):
        raise product_in_use()
    return row


def update_product(shop_id: str, product_id: str, body: ProductUpdateRequest) -> Product:
    """Endpoint 28: change the name, the price or the images of a product that no order holds."""
    row = editable_row(shop_id, product_id)
    sent = body.model_fields_set
    problems = [
        ApiFieldError(field=field, message_vi=_BLANK_VI)
        for field in ("name", "price_vnd", "image_ids")
        if field in sent and getattr(body, field) is None
    ]
    if not sent:
        problems.append(ApiFieldError(field="body", message_vi=_BLANK_VI))
    changes: dict[str, Any] = {}
    if body.name is not None:
        name = body.name.strip()
        if not name:
            problems.append(ApiFieldError(field="name", message_vi=_BLANK_VI))
        changes["name"] = name
    if body.price_vnd is not None:
        changes["price_vnd"] = body.price_vnd
    if problems:
        raise validation_failed(problems)
    if body.image_ids is not None:
        changes["image_ids"] = list(body.image_ids)
        changes["image_keys"] = _check_images(
            shop_id, body.image_ids, dict(zip(row["image_ids"], row["image_keys"], strict=True))
        )
    placeholders = {f"#c{number}": field for number, field in enumerate(changes)}
    values = {f":c{number}": value for number, value in enumerate(changes.values())}
    assignments = ", ".join(f"#c{number} = :c{number}" for number in range(len(changes)))
    try:
        updated = db.table("products").update_item(
            Key={"shop_id": shop_id, "product_id": product_id},
            UpdateExpression=f"SET {assignments}",
            ConditionExpression="attribute_exists(product_id)",
            ExpressionAttributeNames=placeholders,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise product_not_found() from None
        raise
    return product_of(db.decimals_to_int(dict(updated["Attributes"])))


def delete_product(shop_id: str, product_id: str) -> None:
    """Endpoint 29: delete a product that no order holds. The reference images stay on S3 (lifecycle, or later)."""
    editable_row(shop_id, product_id)
    try:
        db.table("products").delete_item(
            Key={"shop_id": shop_id, "product_id": product_id}, ConditionExpression="attribute_exists(product_id)"
        )
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise product_not_found() from None
        raise


def sample_products(shop_id: str) -> list[dict[str, Any]]:
    """The `products` rows of the shop marked `is_sample`."""
    return db.query_by_shop("products", shop_id, only=Attr("is_sample").eq(True))


def get_many(shop_id: str, product_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The `products` rows of this shop for `product_ids`, by id, in one `BatchGetItem`. Ids with no row are absent."""
    keys = [{"shop_id": shop_id, "product_id": product_id} for product_id in product_ids]
    return {row["product_id"]: row for row in db.batch_get("products", keys)}
