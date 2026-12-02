"""The buyer's capture session (docs/contracts/api.md endpoints 21, 24 to 26, data.md `capture_sessions`).

A session belongs to one request and holds its secret challenge: 3 to 15 beats, each with two variants (the first try
and the one retake). The server hands out one beat at a time and keeps the clock:

- a beat is shown only when the camera runs (`camera_ready`), and the next one only when the previous one is done
  (passed, or failed on its second try). A beat has 20 seconds; the upload URLs and the "done" call are accepted
  for 5 seconds more. The times are the server's (`app.clock`), never the browser's;
- which unit the rotate beat is about stays in the stored challenge until that beat is shown (`BeatView`);
- one beat attempt is a record in `capture_sessions.beats[i].attempts` with what the pipeline will need: the parameters, the S3 keys of
  the 3 frames, the check result, the capture meta and the times. An attempt that failed because the AI function could
  not be reached is removed again (it does not count), so the next call to `next_beat` shows the same attempt;
- every write of the session is conditional on `rev` and raises it by one, so two calls at once cannot both win.

`load_session` is the one place that turns the `tk_buyer` cookie into a session. It checks the signature, the expiry and
the `request_id`; C2d adds the check of the device there.
"""

from __future__ import annotations

import hmac
import logging
import math
from collections.abc import Collection, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from app import audit, clock, cost, db, extra_beat, media
from app.ai_client import AiUnavailable, get_ai_client
from app.config import get_settings
from app.errors import (
    HttpError,
    beat_closed,
    beat_not_ready,
    frame_too_large,
    frames_missing,
    invalid_state,
    not_found,
    session_complete,
    session_expired,
    session_moved,
    unauthenticated,
)
from app.gateway import Request
from app.ids import is_shop_id, is_ulid
from app.pipeline_trigger import get_pipeline_trigger
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiCheckBeatRequest,
    AiErrorResponse,
    BeatCheckInput,
    BeatCheckItem,
    BeatCheckResult,
    BeatCompleteRequest,
    BeatCompleteResult,
    BeatNextStep,
    BeatParams,
    BeatUploadUrls,
    BeatView,
    BuyerSession,
    LogAction,
    LogActor,
)
from app.session import read
from app.signing_key import get_signing_key

logger = logging.getLogger(__name__)

BUYER_COOKIE = "tk_buyer"
BUYER_COOKIE_PATH = "/api/buyer"
SESSION_TTL_S = 30 * 60  # api.md section 2: 30 minutes from the moment the request is sent
ROW_TTL_AFTER_EXPIRY_S = 24 * 60 * 60  # data.md: `ttl` = `expires_at` + 1 day
BEAT_LIMIT_S = 20
GRACE_S = 5  # upload URLs and "done" are accepted this long after the deadline
MAX_ATTEMPTS = 2
_ROUNDS = 3  # tries of `expire_if_due` when the rows changed between the read and the write
FRAMES_PER_ATTEMPT = 3
MAX_FRAME_BYTES = 1_572_864  # 1.5 MB

LATE_HINT_VI = "Đã quá thời gian của nhịp này."  # the fixed sentence of hint_code `late` (ai.md section 5)
BUSY_HINT_VI = "Hệ thống đang bận. Hãy thử lại sau ít giây."  # `service_busy`
_FALLBACK_HINT_VI = "Chưa đạt yêu cầu. Bạn chụp lại theo hướng dẫn nhé."

SCHEMA_VERSION = "1.0"

# Beat and session states as stored (the same words as the contract's `BeatStatus` and `CaptureSessionStatus`).
PENDING, ISSUED, PASSED, FAILED = "pending", "issued", "passed", "failed"
OPEN, COMPLETE, EXPIRED = "open", "complete", "expired"
ASSESSING, EXTRA_PENDING = extra_beat.ASSESSING, extra_beat.EXTRA_PENDING  # P1 (api.md section 6)
REQUEST_AWAITING_EXTRA = extra_beat.REQUEST_AWAITING
# A running extra attempt must be able to finish before the 10 minutes are over: the beat's time and the grace.
ATTEMPT_ALLOWANCE_S = BEAT_LIMIT_S + GRACE_S

Event = tuple[LogActor, LogAction, str]


# ---------------------------------------------------------------------------------------------- helpers


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


def _iso(moment: datetime) -> str:
    return clock.iso_utc(moment)


def frame_key(shop_id: str, request_id: str, index: int, attempt: int, frame: int) -> str:
    """`frames/{shop_id}/{request_id}/b{index}-a{attempt}-f{frame}.jpg` (data.md section 3)."""
    return f"frames/{shop_id}/{request_id}/b{index}-a{attempt}-f{frame}.jpg"


def _open_attempt(beat: dict[str, Any]) -> dict[str, Any] | None:
    attempts = beat["attempts"]
    return attempts[-1] if attempts and attempts[-1]["completed_at"] is None else None


def new_session_row(
    shop_id: str,
    request_id: str,
    challenge: dict[str, Any],
    units: list[dict[str, Any]],
    dev: str,
    created: datetime,
) -> dict[str, Any]:
    """The `capture_sessions` row of a new request.

    `units` are the photographed lines, each `{item_id, product_name, item_label, group, wrong_item_kind,
    damage_location_vi}`: the names the beat views show and what the beat checker is told about each line.
    """
    expires = created + timedelta(seconds=SESSION_TTL_S)
    return {
        "request_id": request_id,
        "shop_id": shop_id,
        "challenge": challenge,
        "units": units,
        "beats": [{"index": beat["index"], "status": PENDING, "attempts": []} for beat in challenge["beats"]],
        "current_index": 1,
        "device_nonce": dev,
        "status": OPEN,
        "rev": 0,
        "created_at": _iso(created),
        "expires_at": _iso(expires),
        "ttl": int(expires.timestamp()) + ROW_TTL_AFTER_EXPIRY_S,
    }


# -------------------------------------------------------------------------------------------- loading


@dataclass(frozen=True, slots=True)
class LoadedSession:
    row: dict[str, Any]
    shop_id: str
    request_id: str
    dev: str
    now: datetime


def load_session(request: Request) -> LoadedSession:
    """The session of the `tk_buyer` cookie.

    - No cookie, a bad signature, claims that are not ours, or no such session: `401 unauthenticated`.
    - A genuine cookie that is past its expiry, or a session past its `expires_at`: `410 session_expired`. The
      cookie's `exp` is read here instead of in `session.read`, so that an old cookie says "expired" and not "no
      session". An open session that has run out is marked `expired` (and its request `capture_expired`, with what
      was captured so far).
    - A request the seller reopened (`reopened`): `410 session_expired`, and the session is marked `expired`.

    C2d adds the check of `dev` (`409 session_moved`) here, and only here.
    """
    value = request.cookies.get(BUYER_COOKIE)
    if not value:
        raise unauthenticated()
    now = clock.now()
    payload = read(value, typ="buyer", key=get_signing_key(), now_s=0)  # signature, `typ` and `v`; `exp` just below
    shop_id, request_id, dev = payload.get("shop_id"), payload.get("request_id"), payload.get("dev")
    if not (isinstance(shop_id, str) and is_shop_id(shop_id) and isinstance(request_id, str) and is_ulid(request_id)):
        raise unauthenticated()
    if not isinstance(dev, str) or not dev:
        raise unauthenticated()
    row = db.get_item("capture_sessions", {"request_id": request_id})
    cookie_expired = int(payload["exp"]) <= int(now.timestamp())
    if row is None or row.get("shop_id") != shop_id:
        if cookie_expired:
            raise session_expired()
        raise unauthenticated()
    if extra_beat.session_due(row, now):
        # (P1) The 10 minutes of the extra beat are over: end the phase before anything else is looked at, the
        # session's own `expires_at` included. The row read again is what the winner of that write left.
        row = extra_beat.settle_session(row, now)
    if cookie_expired or _parse(row["expires_at"]) <= now:
        _mark_expired(row, now)
        raise session_expired()
    request_row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id})
    if request_row is not None and request_row.get("status") == "reopened":
        _expire_session_only(row)  # the seller took the request back: this session is over
        raise session_expired()
    if not hmac.compare_digest(str(row.get("device_nonce", "")).encode(), dev.encode()):
        raise session_moved()  # the session moved to another device (C2d): this cookie is the old one
    return LoadedSession(row=row, shop_id=shop_id, request_id=request_id, dev=dev, now=now)


def device_nonce_update(row: dict[str, Any], dev: str) -> dict[str, Any]:
    """The `TransactItems` entry that gives an open session a new `device_nonce`, conditional on `rev` (C2d)."""
    return {
        "Update": {
            "TableName": db.table_name("capture_sessions"),
            "Key": {"request_id": row["request_id"]},
            "UpdateExpression": "SET device_nonce = :dev, rev = :new",
            "ConditionExpression": "rev = :rev AND (#s = :open OR #s = :extra_pending)",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": {
                ":dev": dev,
                ":open": OPEN,
                ":extra_pending": EXTRA_PENDING,
                ":rev": row["rev"],
                ":new": row["rev"] + 1,
            },
        }
    }


def _mark_expired(row: dict[str, Any], now: datetime) -> None:
    """An open session that ran out (found by its own `expires_at`) ends its request too: `capture_expired`, with the
    order lines freed (`expire_if_due`)."""
    if row.get("status") != OPEN:
        return
    request_row = db.get_item("requests", {"shop_id": row["shop_id"], "request_id": row["request_id"]})
    if request_row is not None:
        expire_if_due(request_row, now, force=True)


# ----------------------------------------------------------------------------- the end of a capture (F3)


def request_due(row: Mapping[str, Any], now: datetime) -> bool:
    """A `capturing` request whose 30 minutes (`capture_expires_at`) are over."""
    stamp = row.get("capture_expires_at")
    return row.get("status") == "capturing" and bool(stamp) and _parse(str(stamp)) <= now


def _unlock_item(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """The `orders` entry that frees the lines of the request that still point at it: `REMOVE
    active_requests.<item_id>`, each only while it holds this `request_id` (the form of `inbox._unlock_update`).
    None when no line is locked by it."""
    order = db.get_item(
        "orders", {"shop_id": row["shop_id"], "order_code": row["order_code"]}, attributes=["active_requests"]
    )
    held: Mapping[str, Any] = (order or {}).get("active_requests") or {}
    item_ids = [item["item_id"] for item in row["items"] if held.get(item["item_id"]) == row["request_id"]]
    if not item_ids:
        return None
    names = {f"#i{number}": item_id for number, item_id in enumerate(item_ids)}
    return {
        "Update": {
            "TableName": db.table_name("orders"),
            "Key": {"shop_id": row["shop_id"], "order_code": row["order_code"]},
            "UpdateExpression": "REMOVE " + ", ".join(f"active_requests.{name}" for name in names),
            "ConditionExpression": " AND ".join(f"active_requests.{name} = :rid" for name in names),
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": {":rid": row["request_id"]},
        }
    }


def expire_if_due(row: dict[str, Any], now: datetime | None = None, *, force: bool = False) -> dict[str, Any]:
    """The request row to use after the deadline check of every read (13, 14, 19, 20, the order list, 21 to 26).

    A `capturing` request past `capture_expires_at` (or any `capturing` one with `force`, when the session itself says
    it ran out) ends in one `TransactWriteItems`:

    - `requests`: `capture_expired`, with what was captured so far (when the session row is still there);
    - `capture_sessions`: `expired` (only while `open`, and only if nobody wrote it since it was read);
    - `orders`: the lines of the request freed, each only while it still holds this request.

    Of two readers that both see the end, one writes; the other meets the condition, reads the row again and takes
    what the winner wrote. Only the winner logs `capture_expired`. A request that is not `capturing`, or not due, is
    returned as it is. There is no background job: the clock is the server's, read when somebody asks.
    """
    now = now or clock.now()
    key = {"shop_id": row["shop_id"], "request_id": row["request_id"]}
    for _ in range(_ROUNDS):
        if row.get("status") != "capturing" or not (force or request_due(row, now)):
            return row
        session_row = db.get_item("capture_sessions", {"request_id": row["request_id"]})
        if session_row is not None and session_row.get("status") != OPEN:
            session_row = None  # not open any more: only the request ends
        sets = ["#s = :expired", "updated_at = :now"]
        values: dict[str, Any] = {":expired": "capture_expired", ":capturing": "capturing", ":now": _iso(now)}
        if session_row is not None:
            sets.append("capture = :capture")
            values[":capture"] = capture_summary(session_row)
        transaction: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": key,
                    "UpdateExpression": "SET " + ", ".join(sets),
                    "ConditionExpression": "#s = :capturing",
                    "ExpressionAttributeNames": {"#s": "status"},
                    "ExpressionAttributeValues": values,
                }
            }
        ]
        if session_row is not None:
            transaction.append(
                {
                    "Update": {
                        "TableName": db.table_name("capture_sessions"),
                        "Key": {"request_id": row["request_id"]},
                        "UpdateExpression": "SET #s = :expired, rev = :new",
                        "ConditionExpression": "rev = :rev AND #s = :open",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {
                            ":expired": EXPIRED,
                            ":open": OPEN,
                            ":rev": session_row["rev"],
                            ":new": session_row["rev"] + 1,
                        },
                    }
                }
            )
        unlock = _unlock_item(row)
        if unlock is not None:
            transaction.append(unlock)
        client: Any = db.dynamodb_client()
        try:
            client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                raise
            fresh = db.get_item("requests", key)  # the winner's row, or the same one when a line or the session moved
            if fresh is None:
                return row
            row = fresh
            continue
        audit.record_best_effort(
            row["shop_id"], row["request_id"], LogActor.system, LogAction.capture_expired, "Phiên chụp đã hết hạn."
        )
        break
    return db.get_item("requests", key) or row


def settle_locks(
    order: dict[str, Any], now: datetime | None = None, *, only: Collection[str] | None = None
) -> dict[str, Any]:
    """The `orders` row to use after the buyer-side deadline check (19, 20): every line locked by a `capturing`
    request that ran out ends that request (`expire_if_due`), then the order is read again. `only` limits the check to
    those lines (item ids). One read per locking request; no table is scanned. Without such a request, `order` as is."""
    now = now or clock.now()
    held: Mapping[str, Any] = order.get("active_requests") or {}
    request_ids = {str(rid) for item_id, rid in held.items() if only is None or item_id in only}
    ended = False
    for request_id in request_ids:
        request_row = db.get_item("requests", {"shop_id": order["shop_id"], "request_id": request_id})
        if request_row is not None and request_due(request_row, now):
            expire_if_due(request_row, now)
            ended = True
    if not ended:
        return order
    return db.get_item("orders", {"shop_id": order["shop_id"], "order_code": order["order_code"]}) or order


def _expire_session_only(row: dict[str, Any]) -> None:
    """Best effort: mark a session `expired` (conditional on `rev`) and keep what it captured in `requests.capture`.
    The request stays as the seller set it (`reopened`): its `status` does not change."""
    if row.get("status") == EXPIRED:
        return
    try:
        db.dynamodb_client().transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": db.table_name("capture_sessions"),
                        "Key": {"request_id": row["request_id"]},
                        "UpdateExpression": "SET #s = :expired, rev = :new",
                        "ConditionExpression": "rev = :rev",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":expired": EXPIRED, ":rev": row["rev"], ":new": row["rev"] + 1},
                    }
                },
                {
                    "Update": {
                        "TableName": db.table_name("requests"),
                        "Key": {"shop_id": row["shop_id"], "request_id": row["request_id"]},
                        "UpdateExpression": "SET capture = :capture, updated_at = :now",
                        "ConditionExpression": "#s = :reopened",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {
                            ":reopened": "reopened",
                            ":capture": capture_summary(row),
                            ":now": _iso(clock.now()),
                        },
                    }
                },
            ]
        )
    except ClientError:
        return  # a write of the session or of the request got in first: the next call finds it still reopened


# -------------------------------------------------------------------------------------------- views


def _quantities(state: dict[str, Any]) -> dict[str, int]:
    """`item_id` -> quantity of the request's lines. A line made before the quantity existed has none: one unit."""
    request_row = db.get_item("requests", {"shop_id": state["shop_id"], "request_id": state["request_id"]})
    lines = [] if request_row is None else request_row["items"]
    return {line["item_id"]: int(line.get("quantity", 1)) for line in lines}


def _beat_view(state: dict[str, Any], beat: dict[str, Any], attempt: dict[str, Any], now: datetime) -> BeatView:
    """The `BeatView` of an issued attempt. This is the only place the units of a beat are named for the buyer."""
    challenge_beat = extra_beat.challenge_beat_at(state, beat["index"])
    units = {unit["item_id"]: unit for unit in state["units"]}
    members = [units[item_id] for item_id in challenge_beat["item_ids"]]
    variant = challenge_beat["variants"][attempt["attempt"] - 1]
    quantities = _quantities(state)
    return BeatView.model_validate(
        {
            "index": beat["index"],
            "role": challenge_beat["role"],
            "attempt": attempt["attempt"],
            "max_attempts": MAX_ATTEMPTS,
            "template_id": challenge_beat["template_id"],
            "product_names": [member["product_name"] for member in members],
            "item_labels": [member["item_label"] for member in members],
            "item_quantities": [quantities.get(member["item_id"], 1) for member in members],
            "instruction_vi": variant["instruction_vi"],
            "time_limit_s": BEAT_LIMIT_S,
            "issued_at": attempt["issued_at"],
            "deadline_at": attempt["deadline_at"],
            "server_now": _iso(now),
        }
    )


def session_view(loaded: LoadedSession) -> BuyerSession:
    """Endpoint 21. The beats are only an index and a status, so a beat that was not shown yet reveals nothing.

    (P1) With the extra beat switched on the answer also holds `server_now`, and `extra_expires_at` and `extra_items`
    while the session is `extra_pending`. They never name a target signal, a label or a score.
    """
    state = loaded.row
    current: BeatView | None = None
    if state["status"] in (OPEN, EXTRA_PENDING):
        beat = state["beats"][state["current_index"] - 1]
        attempt = _open_attempt(beat)
        if attempt is not None:
            current = _beat_view(state, beat, attempt, loaded.now)
    quantities = _quantities(state)
    view: dict[str, Any] = {
        "status": state["status"],
        "capture_expires_at": state["expires_at"],
        # Every photographed line (group a or b), never only the one a beat names: no hint of the rotate beat.
        "items": [
            {"item_label": unit["item_label"], "quantity": quantities.get(unit["item_id"], 1)}
            for unit in state["units"]
        ],
        "beats": [{"index": beat["index"], "status": beat["status"]} for beat in state["beats"]],
        "current_beat": current,
    }
    if extra_beat.enabled() or state["status"] in (ASSESSING, EXTRA_PENDING):
        view["server_now"] = _iso(loaded.now)
        waiting = state["status"] == EXTRA_PENDING
        view["extra_expires_at"] = state.get("extra_deadline_at") if waiting else None
        if waiting:
            units = {unit["item_id"]: unit for unit in state["units"]}
            view["extra_items"] = [
                {"item_label": units[entry["item_id"]]["item_label"], "quantity": quantities.get(entry["item_id"], 1)}
                for entry in extra_beat.pending_entries(state)
            ]
    return BuyerSession.model_validate(view)


# ----------------------------------------------------------------------------------------- state changes


def _beat_at(state: dict[str, Any], index: int) -> dict[str, Any]:
    if not 1 <= index <= len(state["beats"]):
        raise not_found()
    beat: dict[str, Any] = state["beats"][index - 1]
    return beat


def _issue(state: dict[str, Any], beat: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Start the next attempt of `beat`: attempt number = attempts so far + 1, with its own variant and a new clock."""
    number = len(beat["attempts"]) + 1
    if number > MAX_ATTEMPTS:
        raise invalid_state()
    challenge_beat = extra_beat.challenge_beat_at(state, beat["index"])
    variant = challenge_beat["variants"][number - 1]
    record: dict[str, Any] = {
        "attempt": number,
        "params": variant["params"],
        "instruction_vi": variant["instruction_vi"],
        "outcome": None,
        "hint_vi": None,
        "frame_keys": [],
        "best_frame_index": None,
        "check": None,
        "capture_meta": None,
        "issued_at": _iso(now),
        "deadline_at": _iso(now + timedelta(seconds=BEAT_LIMIT_S)),
        "completed_at": None,
    }
    beat["attempts"].append(record)
    beat["status"] = ISSUED
    return record


def _close(
    state: dict[str, Any],
    beat: dict[str, Any],
    attempt: dict[str, Any],
    *,
    outcome: str,
    hint_vi: str | None,
    now: datetime,
    events: list[Event],
) -> BeatNextStep:
    """Record how an attempt ended and move the session on: a retake, the next beat, or the end."""
    attempt["outcome"] = outcome
    attempt["hint_vi"] = hint_vi
    attempt["completed_at"] = _iso(now)
    if outcome == "pass":
        beat["status"] = PASSED
    elif attempt["attempt"] >= MAX_ATTEMPTS:
        beat["status"] = FAILED
    else:
        return BeatNextStep.retry  # the beat stays `issued`; the buyer asks for the retake with next_beat
    verdict_vi = "đạt" if beat["status"] == PASSED else "không đạt"
    events.append((LogActor.buyer, LogAction.beat_completed, f"Nhịp {beat['index']} đã xong: {verdict_vi}."))
    if beat["index"] >= len(state["beats"]):
        if state["status"] == OPEN:
            # With the extra beat on, the session waits for the first assessment to say whether a beat is added.
            state["status"] = ASSESSING if extra_beat.enabled() else COMPLETE
        # In `extra_pending` the last extra beat closing ends the phase: the caller does that (extra_beat.run_end).
        events.append((LogActor.buyer, LogAction.capture_completed, "Người mua đã chụp xong mọi nhịp."))
        return BeatNextStep.done
    state["current_index"] = beat["index"] + 1
    return BeatNextStep.next_beat


def _attempt_summary(attempt: dict[str, Any], *, frames_deleted: bool = False) -> dict[str, Any]:
    """An attempt as `AttemptView` with `s3_key` in place of `url` (what `app.inbox` reads back). Nothing else of the
    session's attempt record goes here: `params`, `check` and the like stay in `capture_sessions`.

    Once the frames of the request were deleted (C4, `cleanup.py` sets `frames_deleted` on the session) no `s3_key` is
    written again: `frames` stays empty."""
    return {
        "attempt": attempt["attempt"],
        "instruction_vi": attempt["instruction_vi"],
        "outcome": attempt["outcome"],
        "hint_vi": attempt["hint_vi"],
        "frames": []
        if frames_deleted
        else [{"frame_index": number, "s3_key": key} for number, key in enumerate(attempt["frame_keys"])],
        "issued_at": attempt["issued_at"],
        "completed_at": attempt["completed_at"],
    }


def capture_summary(state: dict[str, Any]) -> list[dict[str, Any]]:
    """`requests.capture` (data.md): the beats as `CaptureBeatView`, with `s3_key` instead of `url` in each frame.
    (P1) The extra beats come after the others, in index order."""
    summary: list[dict[str, Any]] = []
    deleted = bool(state.get("frames_deleted", False))
    for challenge_beat, beat in zip(extra_beat.planned_beats(state), state["beats"], strict=True):
        summary.append(
            {
                "index": beat["index"],
                "role": challenge_beat["role"],
                "template_id": challenge_beat["template_id"],
                "item_ids": challenge_beat["item_ids"],
                "status": beat["status"],
                "attempts": [_attempt_summary(attempt, frames_deleted=deleted) for attempt in beat["attempts"]],
            }
        )
    return summary


def _save(
    loaded: LoadedSession,
    state: dict[str, Any],
    *,
    finish_request: bool,
    record_capture: bool = False,
    closed_extra: Sequence[str] = (),
) -> None:
    """Write the session, conditional on `rev`. With `finish_request` the request moves to `assessing` and gets its
    `capture` in the same transaction. With `record_capture` (an attempt just closed) the request gets its `capture`
    summary and keeps its status. A lost race (or a request that is no longer `capturing`) is `409 invalid_state`.

    (P1) In the extra beat phase the request is `awaiting_extra` instead of `capturing`, and `closed_extra` names the
    lines whose extra beat closed in this write: their `extra.status` becomes `done` in the same update. A write
    lost to the end of the phase (the deadline, the seller) is `409 session_complete`, not `invalid_state`."""
    row = loaded.row
    waiting_status = REQUEST_AWAITING_EXTRA if row["status"] == EXTRA_PENDING else "capturing"
    items: list[dict[str, Any]] = [
        {
            "Update": {
                "TableName": db.table_name("capture_sessions"),
                "Key": {"request_id": loaded.request_id},
                "UpdateExpression": "SET beats = :beats, current_index = :ci, #s = :status, started = :started, rev = :new",
                "ConditionExpression": "rev = :rev",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": {
                    ":beats": state["beats"],
                    ":ci": state["current_index"],
                    ":status": state["status"],
                    ":started": bool(state.get("started", False)),
                    ":rev": row["rev"],
                    ":new": row["rev"] + 1,
                },
            }
        }
    ]
    if finish_request:
        items.append(
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": {"shop_id": loaded.shop_id, "request_id": loaded.request_id},
                    "UpdateExpression": "SET #s = :assessing, capture = :capture, updated_at = :now",
                    "ConditionExpression": "#s = :capturing",
                    "ExpressionAttributeNames": {"#s": "status"},
                    "ExpressionAttributeValues": {
                        ":assessing": "assessing",
                        ":capturing": "capturing",
                        ":capture": capture_summary(state),
                        ":now": _iso(loaded.now),
                    },
                }
            }
        )
    elif record_capture:
        sets = "capture = :capture, updated_at = :now"
        names: dict[str, str] = {"#s": "status"}
        values: dict[str, Any] = {
            ":capturing": waiting_status,
            ":capture": capture_summary(state),
            ":now": _iso(loaded.now),
        }
        if closed_extra:
            request_row = db.get_item("requests", {"shop_id": loaded.shop_id, "request_id": loaded.request_id})
            more_sets, more_names, more_values = extra_beat.done_sets(request_row, closed_extra)
            sets += ", " + ", ".join(more_sets)
            names |= more_names
            values |= more_values
        items.append(
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": {"shop_id": loaded.shop_id, "request_id": loaded.request_id},
                    "UpdateExpression": "SET " + sets,
                    "ConditionExpression": "#s = :capturing",
                    "ExpressionAttributeNames": names,
                    "ExpressionAttributeValues": values,
                }
            }
        )
    try:
        db.dynamodb_client().transact_write_items(TransactItems=items)  # type: ignore[arg-type]
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
            raise _lost(loaded) from None
        raise


def _lost(loaded: LoadedSession) -> HttpError:
    """The write of a buyer call was cancelled. In the extra beat phase the cause may be that the phase ended (the
    seller decided, the 10 minutes ran out): then the session is no longer `extra_pending` and the answer is
    `409 session_complete`. Any other cancellation is `409 invalid_state`."""
    if loaded.row["status"] == EXTRA_PENDING:
        fresh = db.get_item("capture_sessions", {"request_id": loaded.request_id})
        if fresh is None or fresh["status"] != EXTRA_PENDING:
            return session_complete()
    return invalid_state()


def _after_save(loaded: LoadedSession, events: list[Event], *, finished: bool) -> None:
    """Audit lines, and the start of the pipeline when the last beat is done. Both come after the write."""
    for actor, action, detail in events:
        audit.record_best_effort(loaded.shop_id, loaded.request_id, actor, action, detail)
    if finished:
        try:
            get_pipeline_trigger().start(loaded.shop_id, loaded.request_id)
        except Exception as error:  # noqa: BLE001  the capture is saved; the buyer is done either way
            logger.error("pipeline_start_failed request_id=%s type=%s", loaded.request_id, type(error).__name__)
            hand_to_seller(loaded.shop_id, loaded.request_id)


def hand_to_seller(shop_id: str, request_id: str) -> None:
    """The pipeline could not be started: the request goes from `assessing` to `needs_human` (conditional, so a
    pipeline that did start is never overwritten) and the seller decides without a verdict."""
    for _attempt in range(3):
        session = db.get_item("capture_sessions", {"request_id": request_id}, attributes=["status", "rev"])
        items: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": {"shop_id": shop_id, "request_id": request_id},
                    "UpdateExpression": "SET #s = :needs_human, updated_at = :now",
                    "ConditionExpression": "#s = :assessing",
                    "ExpressionAttributeNames": {"#s": "status"},
                    "ExpressionAttributeValues": {
                        ":needs_human": "needs_human",
                        ":assessing": "assessing",
                        ":now": _iso(clock.now()),
                    },
                }
            }
        ]
        if session is not None and session.get("status") == "assessing":
            # (P1) The session is `assessing` while the first round runs: it ends with the request, like the pipeline.
            items.append(
                {
                    "Update": {
                        "TableName": db.table_name("capture_sessions"),
                        "Key": {"request_id": request_id},
                        "UpdateExpression": "SET #s = :complete ADD rev :one",
                        "ConditionExpression": "#s = :assessing AND rev = :rev",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {
                            ":complete": "complete",
                            ":assessing": "assessing",
                            ":rev": session["rev"],
                            ":one": 1,
                        },
                    }
                }
            )
        try:
            db.dynamodb_client().transact_write_items(TransactItems=items)  # type: ignore[arg-type]
            break
        except ClientError:
            current = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id}, attributes=["status"])
            if current is None or current.get("status") != "assessing":
                return  # the request already moved on
    else:
        return
    audit.record_best_effort(
        shop_id,
        request_id,
        LogActor.system,
        LogAction.assessment_failed,
        "Không khởi động được bước thẩm định. Người bán xem và quyết định.",
    )


# ------------------------------------------------------------------------------------------- endpoint 24


def _closed_extra_items(state: dict[str, Any], beat: dict[str, Any], step: BeatNextStep) -> list[str]:
    """The line whose extra beat has just closed (passed, or failed on its second try): its `extra.status` is `done`."""
    if step is BeatNextStep.retry:
        return []
    entry = extra_beat.entry_at(state, beat["index"])
    return [] if entry is None else [str(entry["item_id"])]


def _end_extra_phase(
    loaded: LoadedSession,
    state: dict[str, Any],
    reason: str,
    closed: Sequence[str],
    events: list[Event],
) -> None:
    """Ask `extra_beat` to end the phase with the session as this call changed it (the beat that closed, `late` or
    not). A cancelled write means the seller or the clock got there first: `409 session_complete`, or
    `invalid_state` when the session is somehow still in the phase."""
    request_row = db.get_item("requests", {"shop_id": loaded.shop_id, "request_id": loaded.request_id})
    won = extra_beat.run_end(
        loaded.row,
        request_row,
        reason,
        loaded.now,
        state=state,
        done_ids=closed,
        capture=capture_summary(state),
    )
    if not won:
        raise _lost(loaded)
    _after_save(loaded, events, finished=False)


def next_beat(loaded: LoadedSession) -> BeatView:
    """Endpoint 24: show the next beat (or retake) and start its clock.

    A beat that is still running is shown again as it is. One that ran past its deadline plus the 5 seconds is
    recorded as `late` first, and then the call goes on to what comes next. When that was the last beat the session
    is complete, and the answer is `409 session_complete`.

    (P1) In the extra beat phase (`extra_pending`) the same holds for the extra beats, and a new attempt is shown only
    when it can end before `extra_deadline_at` (its `time_limit_s` plus the 5 seconds); if not, the phase ends as
    expired and the answer is `409 session_complete`. A session that is `assessing` is `409 session_complete` too.
    """
    state = deepcopy(loaded.row)
    now = loaded.now
    status = state["status"]
    if status not in (OPEN, EXTRA_PENDING):
        raise session_complete() if status in (COMPLETE, ASSESSING) else session_expired()
    extra_phase = status == EXTRA_PENDING
    events: list[Event] = []
    beat = state["beats"][state["current_index"] - 1]
    running = _open_attempt(beat)
    closed_late = False
    closed_extra: list[str] = []
    if running is not None:
        if now <= _parse(running["deadline_at"]) + timedelta(seconds=GRACE_S):
            return _beat_view(state, beat, running, now)
        step = _close(state, beat, running, outcome="late", hint_vi=LATE_HINT_VI, now=now, events=events)
        closed_extra = _closed_extra_items(state, beat, step) if extra_phase else []
        if step is BeatNextStep.done:
            if extra_phase:
                _end_extra_phase(loaded, state, extra_beat.CLOSED, closed_extra, events)
            else:
                _save(loaded, state, finish_request=True)
                _after_save(loaded, events, finished=True)
            raise session_complete()
        closed_late = True
        beat = state["beats"][state["current_index"] - 1]
    if extra_phase and now + timedelta(seconds=ATTEMPT_ALLOWANCE_S) > _parse(state["extra_deadline_at"]):
        _end_extra_phase(loaded, state, extra_beat.EXPIRED, closed_extra, events)  # no time left for another try
        raise session_complete()
    first_beat_ever = not state.get("started", False)  # not "no attempts": an uncounted try leaves none behind
    state["started"] = True
    attempt = _issue(state, beat, now)
    if first_beat_ever:
        events.append((LogActor.buyer, LogAction.capture_started, "Người mua mở camera và bắt đầu chụp."))
    _save(loaded, state, finish_request=False, record_capture=closed_late, closed_extra=closed_extra)
    _after_save(loaded, events, finished=False)
    return _beat_view(state, beat, attempt, now)


# ------------------------------------------------------------------------------------------- endpoint 25


def upload_urls(loaded: LoadedSession, index: int) -> BeatUploadUrls:
    """Endpoint 25: three presigned `PUT` URLs for the running attempt, good until its deadline plus 5 seconds."""
    state, now = loaded.row, loaded.now
    if state["status"] not in (OPEN, EXTRA_PENDING):
        raise beat_closed()
    beat = _beat_at(state, index)
    if index > state["current_index"]:
        raise beat_not_ready()
    if index < state["current_index"]:
        raise beat_closed()
    attempt = _open_attempt(beat)
    if attempt is None:
        raise beat_not_ready()  # between a failed try and the retake: next_beat has not shown it yet
    closes = _parse(attempt["deadline_at"]) + timedelta(seconds=GRACE_S)
    if now > closes:
        raise beat_closed()
    lifetime_s = max(1, math.ceil((closes - now).total_seconds()))
    settings = get_settings()
    client = media._client(settings.aws_region)  # the shared S3 client of app.media
    frames = []
    for frame in range(FRAMES_PER_ATTEMPT):
        key = frame_key(loaded.shop_id, loaded.request_id, index, attempt["attempt"], frame)
        url = client.generate_presigned_url(
            "put_object",
            Params={"Bucket": settings.media_bucket, "Key": key, "ContentType": media.JPEG},
            ExpiresIn=lifetime_s,
        )
        frames.append({"frame_index": frame, "upload_url": url})
    return BeatUploadUrls.model_validate(
        {
            "index": index,
            "attempt": attempt["attempt"],
            "content_type": media.JPEG,
            "expires_at": _iso(closes),
            "frames": frames,
        }
    )


# ------------------------------------------------------------------------------------------- endpoint 26


def _best_key(beat: dict[str, Any]) -> str | None:
    """The best frame a beat produced: the one `check_beat` chose in the attempt that passed, else in the last
    attempt that had frames."""
    found: str | None = None
    for attempt in beat["attempts"]:
        keys = attempt["frame_keys"]
        if not keys or attempt["outcome"] is None:
            continue
        chosen = keys[attempt["best_frame_index"] or 0]
        if attempt["outcome"] == "pass":
            return str(chosen)
        found = str(chosen)
    return found


def _compare_key(state: dict[str, Any], beat: dict[str, Any]) -> str | None:
    """`compare_frame_key` of ai.md section 5: the overview of the group for a closeup, the item's closeup for the
    rotate beat, nothing for an overview."""
    challenge_beats = extra_beat.planned_beats(state)
    mine = challenge_beats[beat["index"] - 1]
    earlier = range(beat["index"] - 2, -1, -1)
    if mine["role"] == "closeup":
        for position in earlier:
            if challenge_beats[position]["role"] == "overview":
                return _best_key(state["beats"][position])
    elif mine["role"] in ("rotate", "extra"):  # (P1) the extra beat is compared with the closeup of its line, too
        for position in earlier:
            if (
                challenge_beats[position]["role"] == "closeup"
                and challenge_beats[position]["item_ids"] == mine["item_ids"]
            ):
                return _best_key(state["beats"][position])
    return None


def _check_frames(keys: list[str]) -> None:
    """`HeadObject` on each frame: it exists, is at most 1.5 MB, and is `image/jpeg` (data.md section 3)."""
    found = [media.head(key) for key in keys]
    if any(info is None for info in found):
        raise frames_missing()
    infos = [info for info in found if info is not None]
    if any(info.size > MAX_FRAME_BYTES for info in infos):
        raise frame_too_large()
    if any(info.content_type != media.JPEG for info in infos):
        raise frames_missing()


def build_check_input(
    state: dict[str, Any], beat: dict[str, Any], attempt: dict[str, Any], keys: list[str], request_id: str
) -> BeatCheckInput:
    """The `check_beat` input of one attempt of `beat`, from the session `state` (ai.md section 5).

    `keys` are the S3 keys of the attempt's frames. The evaluation export (`scripts/export_eval.py`) calls this too,
    for the attempts of a stored session, so that its input is the one the model was given.
    """
    challenge_beat = extra_beat.challenge_beat_at(state, beat["index"])
    units = {unit["item_id"]: unit for unit in state["units"]}
    return BeatCheckInput(
        request_id=request_id,
        beat_index=beat["index"],
        role=challenge_beat["role"],
        attempt=attempt["attempt"],
        template_id=challenge_beat["template_id"],
        params=BeatParams.model_validate(attempt["params"]),
        instruction_vi=attempt["instruction_vi"],
        items=[
            BeatCheckItem.model_validate({k: units[item_id][k] for k in BeatCheckItem.model_fields})
            for item_id in challenge_beat["item_ids"]
        ],
        frame_keys=keys,
        compare_frame_key=_compare_key(state, beat),
    )


def _run_check(
    loaded: LoadedSession, state: dict[str, Any], beat: dict[str, Any], attempt: dict[str, Any], keys: list[str]
) -> BeatCheckResult | None:
    """`check_beat`, or None when the AI function could not give an answer (the attempt then does not count)."""
    request = AiCheckBeatRequest(
        schema_version=SCHEMA_VERSION,
        mode="check_beat",
        input=build_check_input(state, beat, attempt, keys, loaded.request_id),
    )
    try:
        answer = get_ai_client().check_beat(request)
    except AiUnavailable:
        return None
    if isinstance(answer, AiErrorResponse):
        cost.add_usage(answer.error.llm_usage, shop_id=loaded.shop_id, request_id=loaded.request_id)
        return None
    cost.add_usage(answer.llm_usage, shop_id=loaded.shop_id, request_id=loaded.request_id)
    return answer


def _result(
    index: int, attempt: int, outcome: str, hint_vi: str | None, step: BeatNextStep, *, counted: bool = True
) -> BeatCompleteResult:
    return BeatCompleteResult.model_validate(
        {
            "index": index,
            "attempt": attempt,
            "outcome": outcome,
            "hint_vi": hint_vi,
            "next": step,
            "attempts_left": MAX_ATTEMPTS - attempt
            if counted
            else 1,  # the contract allows 0 or 1; an uncounted try is not spent
        }
    )


def complete_beat(loaded: LoadedSession, index: int, body: BeatCompleteRequest) -> BeatCompleteResult:
    """Endpoint 26: the buyer says the 3 frames of the running attempt are uploaded.

    Late (past the deadline plus 5 seconds): the attempt counts as `late` and no model is called. Otherwise the
    frames are checked on S3 (a problem there is an error and does not count), then `check_beat` decides `pass`,
    `fail` or `unclear`. If the AI function cannot answer, the answer is `unclear` with a "busy" hint, the attempt is
    not counted, and `next_beat` will show it again with a new clock.
    """
    state = deepcopy(loaded.row)
    now = loaded.now
    if state["status"] not in (OPEN, EXTRA_PENDING):
        if state["status"] in (COMPLETE, ASSESSING) and extra_beat.is_extra_index(state, index):
            raise session_complete()  # (P1) the extra beat was cancelled or ran out of time
        raise invalid_state()
    extra_phase = state["status"] == EXTRA_PENDING
    beat = _beat_at(state, index)
    attempt = _open_attempt(beat)
    if index != state["current_index"] or attempt is None or attempt["attempt"] != body.attempt:
        raise invalid_state()
    number = attempt["attempt"]
    meta = to_contract_json(body.capture_meta)
    events: list[Event] = []
    hint_vi: str | None

    if now > _parse(attempt["deadline_at"]) + timedelta(seconds=GRACE_S):
        attempt["capture_meta"] = meta
        outcome, hint_vi = "late", LATE_HINT_VI
    else:
        keys = [
            frame_key(loaded.shop_id, loaded.request_id, index, number, frame) for frame in range(FRAMES_PER_ATTEMPT)
        ]
        _check_frames(keys)
        check = _run_check(loaded, state, beat, attempt, keys)
        if check is None:
            beat["attempts"].pop()  # not counted: next_beat shows this attempt again
            _save(loaded, state, finish_request=False)
            return _result(index, number, "unclear", BUSY_HINT_VI, BeatNextStep.retry, counted=False)
        outcome = check.outcome.value
        hint_vi = None if outcome == "pass" else (check.hint_vi or _FALLBACK_HINT_VI)
        attempt["frame_keys"] = keys
        attempt["best_frame_index"] = check.best_frame_index
        attempt["check"] = to_contract_json(check)
        attempt["capture_meta"] = meta

    step = _close(state, beat, attempt, outcome=outcome, hint_vi=hint_vi, now=now, events=events)
    closed_extra = _closed_extra_items(state, beat, step) if extra_phase else []
    if extra_phase and step is BeatNextStep.done:
        _end_extra_phase(loaded, state, extra_beat.CLOSED, closed_extra, events)  # lối (a) of data.md
        return _result(index, number, outcome, hint_vi, step)
    finished = step is BeatNextStep.done
    _save(loaded, state, finish_request=finished, record_capture=True, closed_extra=closed_extra)
    _after_save(loaded, events, finished=finished)
    return _result(index, number, outcome, hint_vi, step)
