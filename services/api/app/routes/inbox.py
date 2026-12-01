"""Seller inbox endpoints (docs/contracts/api.md section 5, endpoints 13 to 16).

Each route starts with `require_seller(request)` and passes the `shop_id` it returns on; a shop id is never read from
the body, the query or the URL.
"""

from __future__ import annotations

from app import inbox
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import DecisionRequest
from app.session import require_seller

router = Router()


@router.get("/api/seller/requests")
def list_requests(request: Request) -> Response:
    """Endpoint 13: the inbox. `label=`, `status=` and `order_code=` filter; 400 `validation_failed` for an unknown
    `label` or `status`."""
    shop_id = require_seller(request)
    answer = inbox.list_requests(
        shop_id,
        label=request.query.get("label"),
        status=request.query.get("status"),
        order_code=request.query.get("order_code"),
    )
    return Response.json(answer)


@router.get("/api/seller/requests/{request_id}")
def get_request(request: Request) -> Response:
    """Endpoint 14: the conclusion page of one request. 404 `not_found`."""
    shop_id = require_seller(request)
    return Response.json(inbox.detail(shop_id, request.path_params["request_id"]))


@router.post("/api/seller/requests/{request_id}/decision")
def decide(request: Request) -> Response:
    """Endpoint 15: the seller's decision per item. 400 `validation_failed`, 404 `not_found`, 409 `invalid_state`."""
    shop_id = require_seller(request)
    body = request.parse_body(DecisionRequest)
    return Response.json(inbox.decide(shop_id, request.path_params["request_id"], body))


@router.post("/api/seller/requests/{request_id}/reopen")
def reopen(request: Request) -> Response:
    """Endpoint 16: reopen a request and free its order lines. 404 `not_found`, 409 `invalid_state`."""
    shop_id = require_seller(request)
    return Response.json(inbox.reopen(shop_id, request.path_params["request_id"]))
