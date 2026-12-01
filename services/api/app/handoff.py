"""Moving a capture session to another device (docs/contracts/api.md endpoints 22 and 23, data.md `handoffs`).

The buyer fills the form on a computer, then scans a QR code with a phone. The computer asks for a token (22); the
phone trades it for its own cookie (23). The token is 32 random bytes from `secrets`, shown as base64url (43
characters), and it lives only in the QR URL after the `#`, which a browser never sends. The table keeps its SHA-256
hash, so nothing stored or logged can be turned back into a working token.

Trading a token is one DynamoDB transaction: the token is marked used (conditional on it existing, being unused
and unexpired) and the session gets a new `device_nonce` (conditional on `rev`). Of two trades at once, one wins.
The cookie of the old device carries the old `dev`, so `load_session` answers it with `409 session_moved`.
"""

from __future__ import annotations

import hashlib
import math
import secrets
from datetime import datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from app import audit, capture_session, clock, db, extra_beat
from app.capture_session import LoadedSession
from app.config import get_settings
from app.errors import handoff_invalid, invalid_state, session_complete, session_expired
from app.gateway import session_cookie
from app.schemas.generated import BuyerSession, HandoffCreated, LogAction, LogActor
from app.session import issue
from app.signing_key import get_signing_key

TOKEN_BYTES = 32
HANDOFF_TTL_S = 10 * 60  # api.md section 2: 10 minutes
ROW_TTL_AFTER_EXPIRY_S = 24 * 60 * 60  # data.md: `ttl` = `expires_at` + 1 day
_REDEEM_ROUNDS = 3  # tries when the session changed between the read and the write


def hash_token(token: str) -> str:
    """The SHA-256 hex of a token: the only form of it that is ever stored."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def create(loaded: LoadedSession) -> HandoffCreated:
    """Endpoint 22: a new token for the session of the caller. The URL carries the token after the `#`."""
    status = loaded.row["status"]
    if status in (capture_session.COMPLETE, capture_session.ASSESSING):
        raise session_complete()
    if status not in (capture_session.OPEN, capture_session.EXTRA_PENDING):
        raise session_expired()
    token = secrets.token_urlsafe(TOKEN_BYTES)  # 32 bytes -> 43 characters, no padding
    expires = loaded.now + timedelta(seconds=HANDOFF_TTL_S)
    db.table("handoffs").put_item(
        Item={
            "token_hash": hash_token(token),
            "request_id": loaded.request_id,
            "shop_id": loaded.shop_id,
            "expires_at": clock.iso_utc(expires),
            "ttl": int(expires.timestamp()) + ROW_TTL_AFTER_EXPIRY_S,
        }
    )
    return HandoffCreated.model_validate(
        {"handoff_url": f"{get_settings().public_base_url}/h#{token}", "expires_at": clock.iso_utc(expires)}
    )


def _usable(handoff: dict[str, Any] | None, now_iso: str) -> dict[str, Any]:
    if handoff is None or handoff.get("used_at") is not None or str(handoff.get("expires_at", "")) <= now_iso:
        raise handoff_invalid()
    return handoff


def redeem(token: str) -> tuple[BuyerSession, str]:
    """Endpoint 23: trade a token for the session. Returns the session view and the new `Set-Cookie` value."""
    token_hash = hash_token(token)
    for _ in range(_REDEEM_ROUNDS):
        now = clock.now()
        now_iso = clock.iso_utc(now)
        handoff = _usable(db.get_item("handoffs", {"token_hash": token_hash}), now_iso)
        row = db.get_item("capture_sessions", {"request_id": handoff["request_id"]})
        if row is None or row.get("shop_id") != handoff["shop_id"]:
            raise handoff_invalid()
        if extra_beat.session_due(row, now):
            row = extra_beat.settle_session(row, now)  # (P1) the 10 minutes are over: the phase ends before the check
        if row["status"] in (capture_session.COMPLETE, capture_session.ASSESSING):
            raise session_complete()
        if (
            row["status"] not in (capture_session.OPEN, capture_session.EXTRA_PENDING)
            or datetime.fromisoformat(row["expires_at"]) <= now
        ):
            raise session_expired()
        request_row = db.get_item("requests", {"shop_id": row["shop_id"], "request_id": row["request_id"]})
        if request_row is not None and request_row.get("status") == "reopened":
            raise session_expired()  # the seller took the request back
        dev = secrets.token_urlsafe(16)
        items: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": db.table_name("handoffs"),
                    "Key": {"token_hash": token_hash},
                    "UpdateExpression": "SET used_at = :now",
                    "ConditionExpression": (
                        "attribute_exists(token_hash) AND attribute_not_exists(used_at) AND expires_at > :now"
                    ),
                    "ExpressionAttributeValues": {":now": now_iso},
                }
            },
            capture_session.device_nonce_update(row, dev),
        ]
        try:
            db.dynamodb_client().transact_write_items(TransactItems=items)  # type: ignore[arg-type]
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                raise
            continue  # the token was used or ran out (the next round says so), or the session moved on: read again
        moved = {**row, "device_nonce": dev, "rev": row["rev"] + 1}
        audit.record_best_effort(
            row["shop_id"],
            row["request_id"],
            LogActor.buyer,
            LogAction.handoff_redeemed,
            "Người mua đã chuyển phiên chụp sang điện thoại.",
        )
        remaining_s = max(1, math.ceil((datetime.fromisoformat(row["expires_at"]) - now).total_seconds()))
        value = issue(
            "buyer",
            {"shop_id": row["shop_id"], "request_id": row["request_id"], "dev": dev},
            ttl_s=remaining_s,
            key=get_signing_key(),
            now_s=int(now.timestamp()),
        )
        cookie = session_cookie(
            capture_session.BUYER_COOKIE, value, path=capture_session.BUYER_COOKIE_PATH, max_age_s=remaining_s
        )
        loaded = LoadedSession(row=moved, shop_id=row["shop_id"], request_id=row["request_id"], dev=dev, now=now)
        return capture_session.session_view(loaded), cookie
    raise invalid_state()
