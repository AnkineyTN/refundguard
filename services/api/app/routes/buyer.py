"""Buyer endpoints (docs/contracts/api.md section 6). The buyer has no account."""

from __future__ import annotations

from app import clock, crypto, db, lookup_guard, orders
from app.errors import HttpError, order_fully_requested, order_not_found
from app.gateway import Request, Response
from app.ids import is_shop_id
from app.router import Router
from app.schemas.generated import ApiErrorCode, OrderLookupRequest, ShopPublic
from app.signing_key import get_signing_key

router = Router()


def _shop_not_found() -> HttpError:
    return HttpError(
        404,
        ApiErrorCode.shop_not_found,
        "Không tìm thấy shop này. Bạn kiểm tra lại link hoặc mã QR của shop.",
    )


@router.get("/api/buyer/shops/{shop_id}")
def get_shop(request: Request) -> Response:
    """Endpoint 18: the public name of a shop. Nothing else about the shop or its owner leaves the table."""
    shop_id = request.path_params["shop_id"]
    if not is_shop_id(shop_id):
        raise _shop_not_found()  # the id cannot exist, so DynamoDB is not asked
    item = db.get_item("shops", {"shop_id": shop_id}, attributes=["shop_id", "shop_name"])
    if item is None:
        raise _shop_not_found()
    return Response.json(ShopPublic(shop_id=item["shop_id"], shop_name=item["shop_name"]))


@router.post("/api/buyer/shops/{shop_id}/order-lookup")
def order_lookup(request: Request) -> Response:
    """Endpoint 19: the lines of one order, for the buyer to pick the ones to complain about.

    No model is called here, right or wrong code. A client IP that has had 5 wrong codes in the last 10 minutes is
    locked out (`429 lookup_locked`) before the code is even looked up; a wrong code counts one against its IP.
    """
    shop_id = request.path_params["shop_id"]
    if not is_shop_id(shop_id):
        raise _shop_not_found()  # the id cannot exist, so DynamoDB is not asked
    body = request.parse_body(OrderLookupRequest)
    now_s = clock.epoch_s()
    ip_hash = crypto.keyed_hash(get_signing_key(), lookup_guard.ip_bucket(request.client_ip))
    lookup_guard.ensure_open(ip_hash, now_s)
    row = orders.find_order(shop_id, orders.normalize_code(body.order_code))
    if row is None:
        lookup_guard.record_failure(ip_hash, now_s)
        raise order_not_found()
    result = orders.lookup_view(shop_id, row)
    if all(item.has_active_request for item in result.items):
        raise order_fully_requested()
    return Response.json(result)
