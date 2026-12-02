"""Orders of a shop (docs/contracts/data.md `orders`, api.md endpoints 9 to 12, 19, 30 and 31).

An order has 1 to 10 lines. Each line is one product with a quantity (1 to 99), with the product name and the price
copied in when the order is made, and its own `item_id` (`i1` to `i10`, in line order). A new or edited order never
holds two lines of one product; rows from before that rule may, and are still read. The order starts with
`active_requests: {}` and `has_requests: false`; C2c fills the first in, and sets the second, when a buyer sends a
request.

Every function takes the `shop_id` of the logged-in seller, or, for the buyer's lookup, the shop of the link the buyer
opened. The order is always read and written under that one shop id.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import ClientError

from app import capture_session, clock, db, ids, media, products
from app.errors import (
    HttpError,
    order_code_taken,
    order_has_requests,
    order_not_found,
    product_not_found,
    validation_failed,
)
from app.schemas.generated import (
    ApiErrorCode,
    ApiFieldError,
    BuyerOrderItem,
    BuyerProductImage,
    Order,
    OrderCodeSuggestion,
    OrderCreateItem,
    OrderCreateRequest,
    OrderItem,
    OrderList,
    OrderLookupResult,
    OrderRequestRef,
    OrderUpdateRequest,
)

MAX_LISTED_ORDERS = 500  # the order list is not paged (like the inbox of api.md section 5); newest 500
_SUGGESTION_TRIES = 5
_ITEM_NUMBER = re.compile(r"i(\d+)")
_NULL_PRICE_VI = "Gi\u00e1 kh\u00f4ng \u0111\u01b0\u1ee3c \u0111\u1ec3 tr\u1ed1ng. B\u1ecf tr\u01b0\u1eddng n\u00e0y \u0111\u1ec3 d\u00f9ng gi\u00e1 hi\u1ec7n t\u1ea1i c\u1ee7a s\u1ea3n ph\u1ea9m."
_NULL_QUANTITY_VI = "Số lượng không được để trống. Bỏ trường này để dùng 1."
_DUPLICATE_PRODUCT_VI = "Sản phẩm này đã có trong đơn. Bạn tăng số lượng thay vì thêm dòng mới."
_NO_SAMPLE_VI = "Shop chưa có sản phẩm mẫu để tạo đơn dùng thử."
_TRIAL_MAX_QUANTITY = 3


class OrderCodeError(RuntimeError):
    """No free order code was found in a few tries. It cannot happen in practice: 31^6 codes."""


@dataclass(frozen=True, slots=True)
class Line:
    """One line of a new order. A `price_vnd` of None means the current price of the product."""

    product_id: str
    price_vnd: int | None = None
    quantity: int = 1


# ---------------------------------------------------------------------------------------------- codes


def normalize_code(raw: str) -> str:
    """The code as the shop stores it: all whitespace removed, upper case (api.md, order lookup step 1)."""
    return "".join(raw.split()).upper()


def _exists(shop_id: str, order_code: str) -> bool:
    return db.get_item("orders", {"shop_id": shop_id, "order_code": order_code}, attributes=["order_code"]) is not None


def suggest_code(shop_id: str) -> OrderCodeSuggestion:
    """Endpoint 9: a random `DH-XXXXXX` code that this shop has not used yet."""
    for _ in range(_SUGGESTION_TRIES):
        code = ids.new_order_code()
        if not _exists(shop_id, code):
            return OrderCodeSuggestion(order_code=code)
    raise OrderCodeError("no free order code found")


# -------------------------------------------------------------------------------------------- creating


def _conditional_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _line_items(shop_id: str, lines: Sequence[Line]) -> list[dict[str, Any]]:
    """The `items` of an order row for these lines: ids `i1`.. in line order, name and price copied from the product.

    Raises `404 product_not_found` when a line names a product this shop does not have."""
    found = products.get_many(shop_id, {line.product_id for line in lines})
    if any(line.product_id not in found for line in lines):
        raise product_not_found()
    return [
        {
            "item_id": f"i{number}",
            "product_id": line.product_id,
            "product_name": found[line.product_id]["name"],
            "price_vnd": found[line.product_id]["price_vnd"] if line.price_vnd is None else line.price_vnd,
            "quantity": line.quantity,
            "line_value_vnd": _price_of(found[line.product_id], line) * line.quantity,
        }
        for number, line in enumerate(lines, start=1)
    ]


def _price_of(product: dict[str, Any], line: Line) -> int:
    return int(product["price_vnd"]) if line.price_vnd is None else line.price_vnd


def _line_value(item: dict[str, Any]) -> int:
    return int(item["price_vnd"]) * int(item.get("quantity", 1))


def create_order(shop_id: str, order_code: str, lines: Sequence[Line], *, is_trial: bool = False) -> Order:
    """Write an order and return it.

    Raises `404 product_not_found` when a line names a product this shop does not have, and `409 order_code_taken`
    when the shop already has the code (the Put is conditional, so two requests cannot both win).
    """
    items = _line_items(shop_id, lines)
    row: dict[str, Any] = {
        "shop_id": shop_id,
        "order_code": order_code,
        "items": items,
        "order_value_vnd": sum(_line_value(item) for item in items),
        "created_at": clock.iso_utc(clock.now()),
        "is_trial": is_trial,
        "has_requests": False,
        "active_requests": {},
    }
    try:
        db.table("orders").put_item(Item=row, ConditionExpression="attribute_not_exists(order_code)")
    except ClientError as error:
        if _conditional_failed(error):
            raise order_code_taken() from None
        raise
    return order_of(row, [])


def _lines_of(items: Sequence[OrderCreateItem]) -> list[Line]:
    """The lines of a create or update body, after the checks the schema cannot make: no null price or quantity, and
    no product on two lines. Raises `400 validation_failed` naming each `items.<n>.<field>` that is wrong."""
    problems: list[ApiFieldError] = []
    seen: set[str] = set()
    for number, item in enumerate(items):
        if "price_vnd" in item.model_fields_set and item.price_vnd is None:
            problems.append(ApiFieldError(field=f"items.{number}.price_vnd", message_vi=_NULL_PRICE_VI))
        if "quantity" in item.model_fields_set and item.quantity is None:
            problems.append(ApiFieldError(field=f"items.{number}.quantity", message_vi=_NULL_QUANTITY_VI))
        if item.product_id in seen:
            problems.append(ApiFieldError(field=f"items.{number}.product_id", message_vi=_DUPLICATE_PRODUCT_VI))
        seen.add(item.product_id)
    if problems:
        raise validation_failed(problems)
    return [Line(item.product_id, item.price_vnd, 1 if item.quantity is None else item.quantity) for item in items]


def create_from_request(shop_id: str, body: OrderCreateRequest) -> Order:
    """Endpoint 10."""
    return create_order(shop_id, body.order_code, _lines_of(body.items))


def create_trial_order(shop_id: str) -> Order:
    """Endpoint 11: a trial order of 1 or 2 different sample products of the shop, one line each, at the product's
    price, with a quantity of 1 to 3."""
    samples = products.sample_products(shop_id)
    if not samples:
        raise product_not_found(_NO_SAMPLE_VI)
    chooser = secrets.SystemRandom()
    chosen = chooser.sample(samples, min(chooser.choice((1, 2)), len(samples)))
    lines = [Line(row["product_id"], quantity=1 + secrets.randbelow(_TRIAL_MAX_QUANTITY)) for row in chosen]
    for _ in range(_SUGGESTION_TRIES):
        try:
            return create_order(shop_id, suggest_code(shop_id).order_code, lines, is_trial=True)
        except HttpError as error:
            if error.code is not ApiErrorCode.order_code_taken:
                raise
    raise OrderCodeError("no free order code found")


# ------------------------------------------------------------------------------------- editing, deleting

_UNTOUCHED_CONDITION = (
    "attribute_exists(order_code) AND (attribute_not_exists(has_requests) OR has_requests = :false)"
    " AND (attribute_not_exists(active_requests) OR size(active_requests) = :zero)"
)
_UNTOUCHED_VALUES = {":false": False, ":zero": 0}


def untouched_row(shop_id: str, raw_code: str) -> dict[str, Any]:
    """The row of an order of this shop that has no request: `404 order_not_found`, or `409 order_has_requests`."""
    row = find_order(shop_id, normalize_code(raw_code))
    if row is None:
        raise order_not_found()
    if row.get("has_requests") or row.get("active_requests"):
        raise order_has_requests()
    return row


def _write_refused(shop_id: str, order_code: str) -> HttpError:
    """Why a conditional write on an order failed: the order vanished (404) or a request came in meanwhile (409)."""
    return order_has_requests() if _exists(shop_id, order_code) else order_not_found()


def update_order(shop_id: str, raw_code: str, body: OrderUpdateRequest) -> Order:
    """Endpoint 30: replace every line of an order that has no request. `item_id` start again from `i1`."""
    row = untouched_row(shop_id, raw_code)
    lines = _lines_of(body.items)
    items = _line_items(shop_id, lines)
    try:
        updated = db.table("orders").update_item(
            Key={"shop_id": shop_id, "order_code": row["order_code"]},
            UpdateExpression="SET #items = :items, order_value_vnd = :value",
            ConditionExpression=_UNTOUCHED_CONDITION,
            ExpressionAttributeNames={"#items": "items"},
            ExpressionAttributeValues={
                ":items": items,
                ":value": sum(_line_value(item) for item in items),
                **_UNTOUCHED_VALUES,
            },
            ReturnValues="ALL_NEW",
        )
    except ClientError as error:
        if _conditional_failed(error):
            raise _write_refused(shop_id, row["order_code"]) from None
        raise
    return order_of(db.decimals_to_int(dict(updated["Attributes"])), [])


def delete_order(shop_id: str, raw_code: str) -> None:
    """Endpoint 31: delete an order that has no request."""
    row = untouched_row(shop_id, raw_code)
    try:
        db.table("orders").delete_item(
            Key={"shop_id": shop_id, "order_code": row["order_code"]},
            ConditionExpression=_UNTOUCHED_CONDITION,
            ExpressionAttributeValues=_UNTOUCHED_VALUES,
        )
    except ClientError as error:
        if _conditional_failed(error):
            raise _write_refused(shop_id, row["order_code"]) from None
        raise


# --------------------------------------------------------------------------------------------- reading


def _item_number(item_id: str) -> int:
    found = _ITEM_NUMBER.fullmatch(item_id)
    return int(found.group(1)) if found else 0


def order_of(row: dict[str, Any], refs: Sequence[OrderRequestRef]) -> Order:
    """The contract `Order` for an `orders` row; `refs` are the open requests of its lines."""
    return Order(
        order_code=row["order_code"],
        items=[
            OrderItem(
                item_id=item["item_id"],
                product_id=item["product_id"],
                product_name=item["product_name"],
                price_vnd=item["price_vnd"],
                quantity=item.get("quantity", 1),
                line_value_vnd=item.get("line_value_vnd", _line_value(item)),
            )
            for item in row["items"]
        ],
        order_value_vnd=row["order_value_vnd"],
        created_at=row["created_at"],
        is_trial=bool(row.get("is_trial", False)),
        has_requests=bool(row.get("has_requests", False)),
        active_requests=list(refs),
    )


def _request_refs(row: dict[str, Any], requests_by_id: dict[str, dict[str, Any]]) -> list[OrderRequestRef]:
    """One entry per locked line of the order, in line order: who holds the lock, and its status and label.

    A request that is `reopened` is not listed (api.md), and a lock whose request row is missing cannot be described,
    so it is left out too.
    """
    refs: list[OrderRequestRef] = []
    locked: dict[str, str] = row.get("active_requests") or {}
    for item_id in sorted(locked, key=_item_number):
        request = requests_by_id.get(locked[item_id])
        if request is None or request.get("status") == "reopened":
            continue
        label = next(
            (entry.get("label") for entry in request.get("items", []) if entry.get("item_id") == item_id), None
        )
        refs.append(OrderRequestRef(request_id=locked[item_id], item_id=item_id, status=request["status"], label=label))
    return refs


def list_orders(shop_id: str) -> OrderList:
    """Endpoint 12: the shop's orders, newest first. The `requests` table is read once, and only when some order has
    a locked line.

    (F3) A locking request that is `capturing` past its `capture_expires_at` ends as `capture_expired` first, and its
    lines are free in the answer."""
    rows = db.query_by_shop("orders", shop_id)
    rows.sort(key=lambda row: (row["created_at"], row["order_code"]), reverse=True)
    rows = rows[:MAX_LISTED_ORDERS]
    requests_by_id: dict[str, dict[str, Any]] = {}
    if any(row.get("active_requests") for row in rows):
        now = clock.now()
        for request in db.query_by_shop(
            "requests",
            shop_id,
            attributes=["shop_id", "request_id", "order_code", "status", "items", "capture_expires_at"],
        ):
            if capture_session.request_due(request, now):
                request = capture_session.expire_if_due(request, now)
                for row in rows:  # the lines it held are free now (the transaction freed them in the table)
                    held = row.get("active_requests") or {}
                    if request["status"] == "capture_expired" and request["request_id"] in held.values():
                        row["active_requests"] = {k: v for k, v in held.items() if v != request["request_id"]}
            requests_by_id[request["request_id"]] = request
    return OrderList(items=[order_of(row, _request_refs(row, requests_by_id)) for row in rows])


# ------------------------------------------------------------------------------------ the buyer's lookup


def find_order(shop_id: str, order_code: str) -> dict[str, Any] | None:
    """The `orders` row for a normalized code in this shop, or None."""
    if not ids.is_order_code(order_code):
        return None  # such a code cannot exist, so DynamoDB is not asked
    return db.get_item("orders", {"shop_id": shop_id, "order_code": order_code})


def lookup_view(shop_id: str, row: dict[str, Any]) -> OrderLookupResult:
    """Every line of the order for the buyer to pick from: name, price, quantity, reference images and whether the line
    already has an open request. The images of all the lines come from one `BatchGetItem` on `products`."""
    row = capture_session.settle_locks(row)  # (F3) a line held by a capture that ran out is free, and shown so
    found = products.get_many(shop_id, {item["product_id"] for item in row["items"]})
    locked = row.get("active_requests") or {}
    items: list[BuyerOrderItem] = []
    for item in row["items"]:
        product = found.get(item["product_id"])
        keys = product["image_keys"] if product is not None else []
        items.append(
            BuyerOrderItem(
                item_id=item["item_id"],
                product_id=item["product_id"],
                product_name=item["product_name"],
                price_vnd=item["price_vnd"],
                quantity=item.get("quantity", 1),
                images=[BuyerProductImage(url=media.presign_get(key)) for key in keys],
                has_active_request=item["item_id"] in locked,
            )
        )
    return OrderLookupResult(order_code=row["order_code"], items=items)
