"""The extra beat phase (P1): every state change of it lives here (docs/contracts/api.md section 6, data.md).

When the first assessment of a request leaves a line with the label `need_more_evidence`, the buyer may be asked to
photograph that line once more, in the same session, within 10 minutes. This module owns the phase:

- `invite`: the pipeline asks for the phase (session `assessing` -> `extra_pending`, request `assessing` ->
  `awaiting_extra`, in one transaction);
- the phase ends in one of three ways (data.md, "Ba lối ra"): (a) the last extra beat closed, (b) the 10 minutes ran
  out, (c) the seller decided or reopened. `plan_end` works out what each of them writes, `run_end` writes it (a, b),
  and the seller's endpoints (c) put the same plan into their own transaction. Each way is one `TransactWriteItems`
  conditional on the session's `rev`, so of two readers that both see the end, one writes and the other reads again;
- `settle_session` and `settle_request` are what every read path calls first: past `extra_deadline_at` they end the
  phase (b) before anything is returned. There is no background job: the clock is the server's, read when somebody
  asks.

The stored shape is in data.md ("Nhịp bổ sung (P1)"). Nothing here logs a name, an email or a complaint.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from app import audit, clock, db
from app.config import get_settings
from app.pipeline_trigger import get_pipeline_trigger
from app.schemas.generated import LogAction, LogActor

logger = logging.getLogger(__name__)

EXTRA_BEAT_WINDOW_S = 600  # a constant of the code, not an environment variable (infra.md)
MIN_SESSION_LEFT_S = 60  # no invitation when the session has less than this left

# Session states (`CaptureSessionStatus`).
OPEN, ASSESSING, EXTRA_PENDING, COMPLETE = "open", "assessing", "extra_pending", "complete"
# Beat states (`BeatStatus`).
PENDING, ISSUED, PASSED, FAILED = "pending", "issued", "passed", "failed"
# Request states (`RequestStatus`).
REQUEST_ASSESSING, REQUEST_AWAITING, REQUEST_READY = "assessing", "awaiting_extra", "ready"
# `requests.items[].extra.status` (`ExtraBeatStatus`).
X_PENDING, X_DONE, X_EXPIRED, X_CANCELLED = "pending", "done", "expired", "cancelled"
# Why the phase ended.
CLOSED, EXPIRED, CANCELLED = "closed", "expired", "cancelled"

_ROUNDS = 3  # tries when the session changed between the read and the write

_EXPIRED_VI = "Hết hạn chụp thêm cho {name}."
_CANCELLED_VI = "Nhịp chụp thêm cho {name} đã hủy vì người bán đã xử lý yêu cầu."
_REQUESTED_VI = "Mời người mua chụp thêm một nhịp cho {name}."


def enabled() -> bool:
    """`EXTRA_BEAT_ENABLED`. Only the paths that start the phase look at it; a phase that already began always ends."""
    return get_settings().extra_beat_enabled


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


# ------------------------------------------------------------------------------------------ the plan


def planned_beats(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every planned beat of the session in index order: the challenge's beats, then the extra beats."""
    beats: list[dict[str, Any]] = list(state["challenge"]["beats"])
    beats.extend(entry["beat"] for entry in state.get("extra") or [])
    return beats


def challenge_beat_at(state: Mapping[str, Any], index: int) -> dict[str, Any]:
    """The planned beat with this 1-based index, an extra one included."""
    return planned_beats(state)[index - 1]


def is_extra_index(state: Mapping[str, Any], index: int) -> bool:
    return index > len(state["challenge"]["beats"])


def entry_at(state: Mapping[str, Any], index: int) -> dict[str, Any] | None:
    """The `extra` entry of the beat with this index, or None when it is not an extra beat."""
    for entry in state.get("extra") or []:
        if entry["beat"]["index"] == index:
            found: dict[str, Any] = entry
            return found
    return None


def pending_entries(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The extra entries whose beat is still to be played (not passed, not failed)."""
    return [
        entry
        for entry in state.get("extra") or []
        if state["beats"][entry["beat"]["index"] - 1]["status"] in (PENDING, ISSUED)
    ]


def session_due(row: Mapping[str, Any], now: datetime) -> bool:
    """An `extra_pending` session whose 10 minutes are over."""
    stamp = row.get("extra_deadline_at")
    return row.get("status") == EXTRA_PENDING and bool(stamp) and _parse(str(stamp)) <= now


def request_due(row: Mapping[str, Any], now: datetime) -> bool:
    """An `awaiting_extra` request whose 10 minutes are over."""
    stamp = row.get("extra_deadline_at")
    return row.get("status") == REQUEST_AWAITING and bool(stamp) and _parse(str(stamp)) <= now


def with_extra(session_row: Mapping[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any]:
    """The session as `invite` writes it: the extra beats appended to `beats`, `extra` set, `current_index` on the first."""
    first = len(session_row["beats"]) + 1
    beats = [*session_row["beats"]]
    beats.extend({"index": entry["beat"]["index"], "status": PENDING, "attempts": []} for entry in entries)
    return {**session_row, "beats": beats, "extra": entries, "current_index": first}


@dataclass(frozen=True, slots=True)
class EndPlan:
    """What ending the phase writes. `session_item` is the `TransactItems` entry of the session (None without a
    session row); `item_sets` are the `SET` clauses of `requests` that move the lines' `extra.status` (they use the
    names `#xi`, `#xe`, `#xs` and the values `:xs<n>`)."""

    shop_id: str
    request_id: str
    session_item: dict[str, Any] | None
    item_sets: list[str]
    names: dict[str, str]
    values: dict[str, Any]
    expired: list[str]
    cancelled: list[str]
    reassess: list[str]
    request_status: str
    product_names: dict[str, str]


def plan_end(
    session_row: Mapping[str, Any] | None,
    request_row: Mapping[str, Any],
    reason: str,
    *,
    state: Mapping[str, Any] | None = None,
    done_ids: Collection[str] = (),
    final_status: str | None = None,
) -> EndPlan:
    """What the end of the phase for `reason` writes.

    The lines that are still `pending` become `done` when they are in `done_ids` (their beat closed in this very
    write), else `expired` (`EXPIRED`) or `cancelled` (`CANCELLED`). Lines already `done` stay. The request goes to
    `assessing` when some line is `done` and the phase ended by itself (the lines in `reassess` are assessed again),
    else to `ready`; for `CANCELLED` the caller names the status (`final_status`: `ready` or `reopened`) and nothing is
    assessed again. `state` is the session as it should be stored (beats of this write); without it only `status` and
    `rev` change.
    """
    shop_id, request_id = str(request_row["shop_id"]), str(request_row["request_id"])
    sets: list[str] = []
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    expired: list[str] = []
    cancelled: list[str] = []
    reassess: list[str] = []
    product_names: dict[str, str] = {}
    for position, item in enumerate(request_row["items"]):
        stored = (item.get("extra") or {}).get("status")
        item_id = str(item["item_id"])
        product_names[item_id] = str(item["product_name"])
        if stored == X_DONE:
            reassess.append(item_id)
            continue
        if stored != X_PENDING:
            continue
        if item_id in done_ids:
            new = X_DONE
            reassess.append(item_id)
        elif reason == EXPIRED:
            new = X_EXPIRED
            expired.append(item_id)
        elif reason == CANCELLED:
            new = X_CANCELLED
            cancelled.append(item_id)
        else:
            continue
        sets.append(f"#xi[{position}].#xe.#xs = :xs{position}")
        names |= {"#xi": "items", "#xe": "extra", "#xs": "status"}
        values[f":xs{position}"] = new
    if reason == CANCELLED:
        reassess = []
        status = final_status or REQUEST_READY
    else:
        status = REQUEST_ASSESSING if reassess else REQUEST_READY
    return EndPlan(
        shop_id=shop_id,
        request_id=request_id,
        session_item=None if session_row is None else _session_end(session_row, state),
        item_sets=sets,
        names=names,
        values=values,
        expired=expired,
        cancelled=cancelled,
        reassess=reassess,
        request_status=status,
        product_names=product_names,
    )


def done_sets(
    request_row: Mapping[str, Any] | None, item_ids: Collection[str]
) -> tuple[list[str], dict[str, str], dict[str, Any]]:
    """The `SET` clauses (with their names and values) that mark the lines in `item_ids` as `done`: their extra beat
    closed, but the phase goes on for the other lines. Same names and values as in `EndPlan`."""
    sets: list[str] = []
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    for position, item in enumerate([] if request_row is None else request_row["items"]):
        if item["item_id"] in item_ids and (item.get("extra") or {}).get("status") == X_PENDING:
            sets.append(f"#xi[{position}].#xe.#xs = :xs{position}")
            names |= {"#xi": "items", "#xe": "extra", "#xs": "status"}
            values[f":xs{position}"] = X_DONE
    return sets, names, values


def _session_end(row: Mapping[str, Any], state: Mapping[str, Any] | None) -> dict[str, Any]:
    """The session's own entry of the transaction: `extra_pending` -> `complete`, conditional on `rev`."""
    sets = ["#s = :xcomplete", "rev = :xnew"]
    values: dict[str, Any] = {
        ":xcomplete": COMPLETE,
        ":xpending": EXTRA_PENDING,
        ":xrev": row["rev"],
        ":xnew": row["rev"] + 1,
    }
    if state is not None:
        sets += ["beats = :xbeats", "current_index = :xci", "started = :xstarted"]
        values[":xbeats"] = state["beats"]
        values[":xci"] = state["current_index"]
        values[":xstarted"] = bool(state.get("started", False))
    return {
        "Update": {
            "TableName": db.table_name("capture_sessions"),
            "Key": {"request_id": row["request_id"]},
            "UpdateExpression": "SET " + ", ".join(sets),
            "ConditionExpression": "rev = :xrev AND #s = :xpending",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": values,
        }
    }


def _cancelled(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "TransactionCanceledException"


def run_end(
    session_row: Mapping[str, Any] | None,
    request_row: Mapping[str, Any] | None,
    reason: str,
    now: datetime,
    *,
    state: Mapping[str, Any] | None = None,
    done_ids: Collection[str] = (),
    capture: list[dict[str, Any]] | None = None,
) -> bool:
    """End the phase by itself (`CLOSED` or `EXPIRED`) in one transaction. True when this call wrote it; False when
    the transaction was cancelled (somebody else changed the session or the request first): the caller reads again.

    With a `request_row` that is `awaiting_extra` the request moves too (`plan_end`); `capture` (the summary of the
    beats, when this write changed them) goes in the same update. Without one only the session is closed. After the
    write: the audit lines, and the reassessment is handed to `PipelineFunction`.
    """
    request_ok = request_row is not None and request_row.get("status") == REQUEST_AWAITING
    items: list[dict[str, Any]] = []
    plan: EndPlan | None = None
    if request_ok and request_row is not None:
        plan = plan_end(session_row, request_row, reason, state=state, done_ids=done_ids)
        if plan.session_item is not None:
            items.append(plan.session_item)
        sets = ["#s = :xstatus", "updated_at = :xnow", *plan.item_sets]
        values = {
            **plan.values,
            ":xstatus": plan.request_status,
            ":xnow": clock.iso_utc(now),
            ":xawaiting": REQUEST_AWAITING,
        }
        if capture is not None:
            sets.append("capture = :xcapture")
            values[":xcapture"] = capture
        items.append(
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": {"shop_id": plan.shop_id, "request_id": plan.request_id},
                    "UpdateExpression": "SET " + ", ".join(sets),
                    "ConditionExpression": "#s = :xawaiting",
                    "ExpressionAttributeNames": {**plan.names, "#s": "status"},
                    "ExpressionAttributeValues": values,
                }
            }
        )
    elif session_row is not None:
        items.append(_session_end(session_row, state))
    else:
        return False
    try:
        db.dynamodb_client().transact_write_items(TransactItems=items)  # type: ignore[arg-type]
    except ClientError as error:
        if _cancelled(error):
            return False
        raise
    if plan is not None:
        after_end(plan)
    return True


def after_end(plan: EndPlan) -> None:
    """The audit lines of the lines that ended without a photo, and the reassessment when there is one to run."""
    for item_id in plan.expired:
        audit.record_best_effort(
            plan.shop_id,
            plan.request_id,
            LogActor.system,
            LogAction.extra_beat_expired,
            _EXPIRED_VI.format(name=plan.product_names[item_id]),
        )
    for item_id in plan.cancelled:
        audit.record_best_effort(
            plan.shop_id,
            plan.request_id,
            LogActor.seller,
            LogAction.extra_beat_cancelled,
            _CANCELLED_VI.format(name=plan.product_names[item_id]),
        )
    if plan.request_status == REQUEST_ASSESSING and plan.reassess:
        start_reassessment(plan.shop_id, plan.request_id, plan.reassess)


def start_reassessment(shop_id: str, request_id: str, item_ids: Sequence[str]) -> None:
    """Hand the lines to `PipelineFunction`. When it cannot be started the request goes to `needs_human` (the same
    last resort as the first assessment) instead of staying `assessing` for good."""
    try:
        get_pipeline_trigger().start(shop_id, request_id, list(item_ids))
    except Exception as error:  # noqa: BLE001  the phase is closed in the table either way
        logger.error("pipeline_start_failed request_id=%s type=%s", request_id, type(error).__name__)
        from app import capture_session  # here, not on top: capture_session imports this module

        capture_session.hand_to_seller(shop_id, request_id)


# ------------------------------------------------------------------------------------------ the invitation


def invite(
    session_row: Mapping[str, Any],
    state: Mapping[str, Any],
    request_items: Sequence[Mapping[str, Any]],
    label: str | None,
    score: int | None,
    capture: list[dict[str, Any]],
    now: datetime,
) -> bool:
    """Start the phase (called by the pipeline): session `assessing` -> `extra_pending` and request `assessing` ->
    `awaiting_extra` with the first round's label and score, in one transaction.

    `state` is `with_extra(session_row, entries)`. `extra_deadline_at` = min(`now` + 10 minutes, `expires_at`). True when
    written; False when the transaction was cancelled (the session's `rev` moved, or the request is no longer
    `assessing`): the caller reads both again.
    """
    shop_id, request_id = str(session_row["shop_id"]), str(session_row["request_id"])
    deadline = clock.iso_utc(min(now + timedelta(seconds=EXTRA_BEAT_WINDOW_S), _parse(str(session_row["expires_at"]))))
    entries: list[dict[str, Any]] = state["extra"]
    session_item = {
        "Update": {
            "TableName": db.table_name("capture_sessions"),
            "Key": {"request_id": request_id},
            "UpdateExpression": "SET #s = :xpending, #ex = :xextra, beats = :xbeats, current_index = :xci, "
            "extra_deadline_at = :xdl, rev = :xnew",
            "ConditionExpression": "rev = :xrev AND #s = :xassessing",
            "ExpressionAttributeNames": {"#s": "status", "#ex": "extra"},
            "ExpressionAttributeValues": {
                ":xpending": EXTRA_PENDING,
                ":xassessing": ASSESSING,
                ":xextra": entries,
                ":xbeats": state["beats"],
                ":xci": state["current_index"],
                ":xdl": deadline,
                ":xrev": session_row["rev"],
                ":xnew": session_row["rev"] + 1,
            },
        }
    }
    positions = {str(item["item_id"]): number for number, item in enumerate(request_items)}
    sets = [
        "#s = :xawaiting",
        "#xl = :xlabel",
        "#xt = :xscore",
        "assessed_at = :xnow",
        "extra_deadline_at = :xdl",
        "capture = :xcapture",
        "updated_at = :xnow",
    ]
    values: dict[str, Any] = {
        ":xawaiting": REQUEST_AWAITING,
        ":xassessing": REQUEST_ASSESSING,
        ":xlabel": label,
        ":xscore": score,
        ":xnow": clock.iso_utc(now),
        ":xdl": deadline,
        ":xcapture": capture,
    }
    for number, entry in enumerate(entries):
        sets.append(f"#xi[{positions[entry['item_id']]}].#xe = :xe{number}")
        values[f":xe{number}"] = {
            "status": X_PENDING,
            "target_signal": entry["target_signal"],
            "beat_index": entry["beat"]["index"],
        }
    request_item = {
        "Update": {
            "TableName": db.table_name("requests"),
            "Key": {"shop_id": shop_id, "request_id": request_id},
            "UpdateExpression": "SET " + ", ".join(sets),
            "ConditionExpression": "#s = :xassessing",
            "ExpressionAttributeNames": {
                "#s": "status",
                "#xl": "label",
                "#xt": "trust_score",
                "#xi": "items",
                "#xe": "extra",
            },
            "ExpressionAttributeValues": values,
        }
    }
    transaction: list[dict[str, Any]] = [session_item, request_item]
    try:
        db.dynamodb_client().transact_write_items(TransactItems=transaction)  # type: ignore[arg-type]
    except ClientError as error:
        if _cancelled(error):
            return False
        raise
    names = {str(item["item_id"]): str(item["product_name"]) for item in request_items}
    for entry in entries:
        audit.record_best_effort(
            shop_id,
            request_id,
            LogActor.system,
            LogAction.extra_beat_requested,
            _REQUESTED_VI.format(name=names[entry["item_id"]]),
        )
    return True


# ------------------------------------------------------------------------------------------- reading


def settle_session(row: dict[str, Any], now: datetime) -> dict[str, Any]:
    """The session row to use after the deadline check of every buyer endpoint (21 to 26).

    Not due: `row` as it is. Due: the phase ends by expiry (b) and the row is read again, so the caller sees the
    state the winner wrote, whether that winner was this call or another one.
    """
    for _ in range(_ROUNDS):
        if not session_due(row, now):
            return row
        request_row = db.get_item("requests", {"shop_id": row["shop_id"], "request_id": row["request_id"]})
        if not run_end(row, request_row, EXPIRED, now):
            fresh = db.get_item("capture_sessions", {"request_id": row["request_id"]})
            if fresh is None:
                return row
            row = fresh
            continue
        break
    return db.get_item("capture_sessions", {"request_id": row["request_id"]}) or row


def settle_request(row: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """The request row to use after the deadline check of every seller read (13, 14, 15, 16): see `settle_session`.

    An `awaiting_extra` request past `extra_deadline_at` is ended by expiry (b), and the row is read again.
    """
    now = now or clock.now()
    key = {"shop_id": row["shop_id"], "request_id": row["request_id"]}
    for _ in range(_ROUNDS):
        if not request_due(row, now):
            return row
        session_row = db.get_item("capture_sessions", {"request_id": row["request_id"]})
        if session_row is not None and session_row.get("status") != EXTRA_PENDING:
            session_row = None  # not in the phase any more: the request alone is closed
        if not run_end(session_row, row, EXPIRED, now):
            fresh = db.get_item("requests", key)
            if fresh is None:
                return row
            row = fresh
            continue
        break
    return db.get_item("requests", key) or row
