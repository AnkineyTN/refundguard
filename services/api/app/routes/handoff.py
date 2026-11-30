"""Buyer endpoints that move a capture session to another device (docs/contracts/api.md section 6, 22 and 23)."""

from __future__ import annotations

from app import capture_session, handoff
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import HandoffRedeemRequest

router = Router()


@router.post("/api/buyer/session/handoff")
def create_handoff(request: Request) -> Response:
    """Endpoint 22: a one-time token, as a URL for the QR code, for the session of the cookie."""
    loaded = capture_session.load_session(request)
    return Response.json(handoff.create(loaded), 201)


@router.post("/api/buyer/handoff/redeem")
def redeem_handoff(request: Request) -> Response:
    """Endpoint 23: trade the token for the session; sets the new `tk_buyer` cookie. Needs no cookie."""
    body = request.parse_body(HandoffRedeemRequest)
    session, cookie = handoff.redeem(body.token)
    return Response.json(session, cookies=[cookie])
