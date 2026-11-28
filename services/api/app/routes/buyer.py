"""Buyer endpoints (docs/contracts/api.md section 6). The buyer has no account."""

from __future__ import annotations

from app import db
from app.errors import HttpError
from app.gateway import Request, Response
from app.ids import is_shop_id
from app.router import Router
from app.schemas.generated import ApiErrorCode, ShopPublic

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
