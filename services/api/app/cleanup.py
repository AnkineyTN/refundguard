"""Deleting the frames of a request now (docs/contracts/api.md endpoints 17 and 27, data.md section 3).

Both the seller (17) and the buyer (27) can delete every frame of one request. The steps, in this order:

1. the session row (when there is one) gets `frames_deleted = true` and its `rev` goes up by one. From then on every
   summary `capture_session` writes into `requests.capture` leaves `frames: []`, and a write that was prepared before
   this step loses the `rev` race (`409 invalid_state`) instead of putting a deleted `s3_key` back;
2. every object under `frames/{shop_id}/{request_id}/` is deleted from S3. `references/` and `samples/` are other
   prefixes and are never touched;
3. the request row gets `frames_deleted = true` and its `capture` is rewritten with `frames: []` in every attempt;
4. one `audit_log` line (`frames_deleted`, actor `seller` or `buyer`), only the first time.

Calling it again is not an error: it deletes what is left (a frame uploaded since) and answers the same.
`shop_id` is always the one of the seller's cookie, or of the buyer's, never of the URL or the body.
"""

from __future__ import annotations

import logging
from typing import Any

from botocore.exceptions import ClientError

from app import audit, capture_session, clock, db, ids, inbox, media
from app.config import get_settings
from app.errors import not_found
from app.schemas.generated import LogAction, LogActor, RequestDetail

logger = logging.getLogger(__name__)

_DELETE_BATCH = 1000  # DeleteObjects takes at most 1000 keys


def frames_prefix(shop_id: str, request_id: str) -> str:
    return f"frames/{shop_id}/{request_id}/"


def _condition_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _mark_session(request_id: str) -> None:
    """Step 1. A request without a session row (nothing to capture, or the row has expired) has nothing to mark."""
    try:
        db.dynamodb_client().update_item(
            TableName=db.table_name("capture_sessions"),
            Key={"request_id": request_id},
            UpdateExpression="SET frames_deleted = :yes ADD rev :one",
            ConditionExpression="attribute_exists(request_id)",
            ExpressionAttributeValues={":yes": True, ":one": 1},
        )
    except ClientError as error:
        if not _condition_failed(error):
            raise


def delete_objects(shop_id: str, request_id: str) -> int:
    """Step 2: delete every object under the request's frame prefix. Returns how many were deleted."""
    settings = get_settings()
    client = media._client(settings.aws_region)  # the shared S3 client of app.media
    prefix = frames_prefix(shop_id, request_id)
    deleted = 0
    page: dict[str, Any] = {"Bucket": settings.media_bucket, "Prefix": prefix}
    while True:
        listing: Any = client.list_objects_v2(**page)
        keys = [entry["Key"] for entry in listing.get("Contents", [])]
        for begin in range(0, len(keys), _DELETE_BATCH):
            batch = keys[begin : begin + _DELETE_BATCH]
            objects: Any = [{"Key": key} for key in batch]
            answer = client.delete_objects(Bucket=settings.media_bucket, Delete={"Objects": objects, "Quiet": True})
            if answer.get("Errors"):
                logger.error("frames_delete_failed request_id=%s count=%d", request_id, len(answer["Errors"]))
                raise RuntimeError("some frames could not be deleted")
            deleted += len(batch)
        if not listing.get("IsTruncated"):
            return deleted
        page["ContinuationToken"] = listing["NextContinuationToken"]


def strip_frames(capture: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`requests.capture` with `frames: []` in every attempt; nothing else of it changes."""
    stripped: list[dict[str, Any]] = []
    for beat in capture:
        attempts = [{**attempt, "frames": []} for attempt in beat.get("attempts", [])]
        stripped.append({**beat, "attempts": attempts})
    return stripped


def _mark_request(shop_id: str, request_id: str) -> bool:
    """Step 3. Returns True when this call is the one that set `frames_deleted` (False: it was already set)."""
    row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id})
    if row is None:
        raise not_found()
    first = not bool(row.get("frames_deleted", False))
    try:
        db.table("requests").update_item(
            Key={"shop_id": shop_id, "request_id": request_id},
            UpdateExpression="SET frames_deleted = :yes, capture = :capture, updated_at = :now",
            ConditionExpression="attribute_exists(request_id)",
            ExpressionAttributeValues={
                ":yes": True,
                ":capture": strip_frames(row.get("capture") or []),
                ":now": clock.iso_utc(clock.now()),
            },
        )
    except ClientError as error:
        if _condition_failed(error):
            raise not_found() from None
        raise
    return first


def delete_frames(shop_id: str, request_id: str, actor: LogActor) -> None:
    """Run the four steps above for one request of `shop_id`. Raises `404 not_found` when the shop has no such request."""
    if not (ids.is_shop_id(shop_id) and ids.is_ulid(request_id)):
        raise not_found()
    if db.get_item("requests", {"shop_id": shop_id, "request_id": request_id}, attributes=["request_id"]) is None:
        raise not_found()
    _mark_session(request_id)
    delete_objects(shop_id, request_id)
    first = _mark_request(shop_id, request_id)
    if first:
        who = "Người bán" if actor is LogActor.seller else "Người mua"
        audit.record_best_effort(shop_id, request_id, actor, LogAction.frames_deleted, f"{who} đã xóa khung hình.")


def seller_delete(shop_id: str, request_id: str) -> RequestDetail:
    """Endpoint 17: the seller deletes the frames of one request of the shop. Answers the request as endpoint 14 does."""
    delete_frames(shop_id, request_id, LogActor.seller)
    return inbox.detail(shop_id, request_id)


def buyer_delete(loaded: capture_session.LoadedSession) -> None:
    """Endpoint 27: the buyer deletes the frames of the request in the `tk_buyer` cookie (already loaded and checked)."""
    delete_frames(loaded.shop_id, loaded.request_id, LogActor.buyer)
