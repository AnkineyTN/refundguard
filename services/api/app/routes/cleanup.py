"""Endpoints 17 and 27: delete the frames of a request now (docs/contracts/api.md sections 5 and 6)."""

from __future__ import annotations

from app import capture_session, cleanup
from app.gateway import Request, Response
from app.router import Router
from app.session import require_seller

router = Router()


@router.delete("/api/seller/requests/{request_id}/frames")
def seller_delete_frames(request: Request) -> Response:
    """Endpoint 17: "Xóa ngay" for the seller. 200 `RequestDetail` with `frames_deleted: true`; 404 `not_found`."""
    shop_id = require_seller(request)
    return Response.json(cleanup.seller_delete(shop_id, request.path_params["request_id"]))


@router.delete("/api/buyer/session/frames")
def buyer_delete_frames(request: Request) -> Response:
    """Endpoint 27: "Xóa ngay" for the buyer, for the request of the `tk_buyer` cookie. 204."""
    cleanup.buyer_delete(capture_session.load_session(request))
    return Response.no_content()
