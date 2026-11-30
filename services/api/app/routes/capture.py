"""Buyer endpoints for sending a request and for the capture session (docs/contracts/api.md section 6, 20 and 21 to 26).

The handoff endpoints (22, 23) belong to C2d and the frame deletion (27) to C4.
"""

from __future__ import annotations

from app import buyer_requests, capture_session
from app.errors import not_found
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import BeatCompleteRequest, BuyerRequestCreate, NextBeatRequest

router = Router()

_MAX_BEAT_INDEX = 25  # contracts: BeatIndex


def _beat_index(request: Request) -> int:
    """The `{index}` of the path. Anything but a whole number from 1 to 25 cannot name a beat."""
    raw = request.path_params["index"]
    if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= _MAX_BEAT_INDEX:
        raise not_found()
    return int(raw)


@router.post("/api/buyer/shops/{shop_id}/requests")
def create_request(request: Request) -> Response:
    """Endpoint 20: send a request for one or more lines of an order; sets the `tk_buyer` cookie when a capture follows."""
    body = request.parse_body(BuyerRequestCreate)
    return buyer_requests.submit(request.path_params["shop_id"], request, body)


@router.get("/api/buyer/session")
def get_session(request: Request) -> Response:
    """Endpoint 21: the state of the capture session."""
    return Response.json(capture_session.session_view(capture_session.load_session(request)))


@router.post("/api/buyer/session/beats/next")
def next_beat(request: Request) -> Response:
    """Endpoint 24: show the next beat (or the retake) once the camera runs."""
    loaded = capture_session.load_session(request)
    request.parse_body(NextBeatRequest)
    return Response.json(capture_session.next_beat(loaded))


@router.post("/api/buyer/session/beats/{index}/upload-urls")
def beat_upload_urls(request: Request) -> Response:
    """Endpoint 25: three presigned `PUT` URLs for the frames of the running beat."""
    index = _beat_index(request)
    return Response.json(capture_session.upload_urls(capture_session.load_session(request), index))


@router.post("/api/buyer/session/beats/{index}/complete")
def beat_complete(request: Request) -> Response:
    """Endpoint 26: the frames are uploaded; check them and say what happens next."""
    index = _beat_index(request)
    loaded = capture_session.load_session(request)
    body = request.parse_body(BeatCompleteRequest)
    return Response.json(capture_session.complete_beat(loaded, index, body))
