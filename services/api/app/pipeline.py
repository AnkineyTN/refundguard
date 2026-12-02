"""`PipelineFunction`: the assessment of a request (docs/contracts/api.md section 7, ai.md section 6).

The API starts this handler with `{"shop_id", "request_id"}` when the buyer's last beat is done (`pipeline_trigger`).
For every photographed unit (group (a) or (b)) it builds an `AssessInput` from `capture_sessions`, calls the AI function
in `assess` mode (at most `ASSESS_CONCURRENCY` calls at a time) and writes the verdict of each unit as soon as it is
there. Then it closes the request:

- every unit has a verdict: the request gets its worst label and lowest score, `assessed_at` and `status: ready`;
- a unit failed (the AI function was unreachable, answered with an error or an unusable verdict, or ran out of time):
  that unit has no verdict, the others keep theirs, and the request becomes `needs_human`;
- the seller reopened the request meanwhile: the pipeline stops and writes nothing more.

(P1, `EXTRA_BEAT_ENABLED`) Two more things happen here, both owned by `app.extra_beat`:

- after a first round in which every unit has a verdict, a unit labelled `need_more_evidence` may get one extra beat
  (`extra_beat` mode of the AI function); then the request is `awaiting_extra` and the session `extra_pending`;
- with `reassess_item_ids` in the event only those units are assessed again (their extra beat is part of the input),
  and the request becomes `ready` whatever the new verdicts are: a second extra beat is never asked for.

Every write to `requests` is conditional on `status = assessing`, so a request that is `ready`, `needs_human` or
`reopened` is never changed, and a second call for such a request does nothing (no model call). The cost of every
call, a failed one included (`error.llm_usage`), goes to the daily counter. Beat data is read from
`capture_sessions.beats[].attempts[]`; `requests.capture` is a summary for the conclusion page and is not touched.

Nothing here logs a name, an email, a complaint or an S3 key: only ids, counts and exception types.
"""

from __future__ import annotations

import logging
import re
import time
from collections import deque
from collections.abc import Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from app import audit, capture_session, clock, cost, db, extra_beat, products
from app.ai_client import AiClient, AiUnavailable, get_ai_client
from app.config import Settings, get_settings
from app.ids import is_shop_id, is_ulid
from app.inbox import request_label_and_score
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiAssessRequest,
    AiErrorResponse,
    AiExtraBeatRequest,
    AssessInput,
    BeatRole,
    ExtraBeatInput,
    ExtraBeatReason,
    LlmTier,
    LlmUsage,
    LogAction,
    LogActor,
    Verdict,
    VerdictLabel,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "1.0"
MAX_SIBLINGS = 3
MAX_REFERENCES = 3
DEFAULT_BUDGET_S = 840.0  # PipelineFunction has 900 s (infra.md section 3); the rest is left to close the request
RESERVE_S = 30.0
# Read timeout of the pipeline's AI client. A strong `assess` may take 45 s per try and 3 tries (llm.md section 3), so
# the 25 s the API keeps for API Gateway would cut a call that is still running. The run budget above bounds the run.
PIPELINE_AI_TIMEOUT_S = 150

ASSESSING = "assessing"
READY = "ready"
NEEDS_HUMAN = "needs_human"

# Result words of `handler`, for the logs and for tests. They carry no data of the request.
SKIPPED = "skipped"
DONE = "ready"
HANDED_TO_SELLER = "needs_human"
STOPPED = "stopped"
AWAITING_EXTRA = "awaiting_extra"  # (P1) the first round is done and the buyer was invited to photograph more

_INVITE_ROUNDS = 3  # tries of the invitation when the session changed between the read and the write
_ITEM_ID = re.compile(r"i([1-9]|10)")

_FAILED_VI = "Thẩm định chưa xong ở {failed} trong {total} sản phẩm. Người bán xem và quyết định."
_READY_VI = "Đã thẩm định xong {total} sản phẩm."
_REASSESSED_VI = "Đã thẩm định lại {total} sản phẩm sau nhịp chụp thêm."
_REASSESS_FAILED_VI = "Thẩm định lại chưa xong ở {failed} trong {total} sản phẩm. Giữ kết luận lần đầu của các sản phẩm đó."
_CRASHED_VI = "Bước thẩm định gặp lỗi. Người bán xem và quyết định."


class _UnitError(Exception):
    """A unit that cannot be assessed (its data is missing or does not fit `AssessInput`). The message is for the log."""


@dataclass(frozen=True, slots=True)
class _Answer:
    """What one `assess` call came to: a verdict, or nothing (`failure` says why), and the cost either way."""

    verdict: Verdict | None
    usage: list[LlmUsage]
    failure: str | None


# ------------------------------------------------------------------------------------------ the input


def _assess_attempt(attempt: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "attempt": attempt["attempt"],
        "params": attempt["params"],
        "instruction_vi": attempt["instruction_vi"],
        "outcome": attempt["outcome"],
        "frame_keys": attempt["frame_keys"],
        "check": attempt.get("check"),
        "capture_meta": attempt.get("capture_meta"),
        "issued_at": attempt["issued_at"],
        "completed_at": attempt.get("completed_at"),
    }


def _beats_of(session: Mapping[str, Any], item_id: str) -> list[dict[str, Any]]:
    """The beats of one unit: the overview of its group, its own closeup, and the rotate beat if it is the unit's.
    (P1) After the extra beat phase also the unit's extra beat, when it was played."""
    beats: list[dict[str, Any]] = []
    for planned, state in zip(extra_beat.planned_beats(session), session["beats"], strict=True):
        role, members = planned["role"], planned["item_ids"]
        mine = (role == "overview" and item_id in members) or (
            role in ("closeup", "rotate", "extra") and members == [item_id]
        )
        if not mine:
            continue
        # An attempt without an outcome is one that never closed; the contract has no place for it.
        attempts = [_assess_attempt(a) for a in state["attempts"] if a.get("outcome") is not None]
        if role == "extra" and not attempts:
            continue  # an extra beat the buyer never played is not evidence
        beats.append(
            {
                "index": state["index"],
                "role": role,
                "template_id": planned["template_id"],
                "status": state["status"],
                "attempts": attempts,
            }
        )
    return beats


def _best_closeup_key(session: Mapping[str, Any], item_id: str) -> str | None:
    """The best frame of the closeup of `item_id`: the frame `check_beat` chose in the attempt that passed."""
    for planned, state in zip(extra_beat.planned_beats(session), session["beats"], strict=True):
        if planned["role"] != "closeup" or planned["item_ids"] != [item_id]:
            continue
        for attempt in state["attempts"]:
            keys = attempt.get("frame_keys") or []
            if attempt.get("outcome") == "pass" and keys:
                index = attempt.get("best_frame_index") or 0
                return str(keys[index if 0 <= index < len(keys) else 0])
    return None


def build_request(
    request_row: Mapping[str, Any],
    session: Mapping[str, Any],
    unit: Mapping[str, Any],
    reference_keys: list[str],
    tier: LlmTier,
) -> AiAssessRequest:
    """The `assess` request of one unit (ai.md section 6). Raises `_UnitError` when the stored data does not fit."""
    item_id = unit["item_id"]
    line = next((item for item in request_row["items"] if item["item_id"] == item_id), None)
    if line is None:
        raise _UnitError("the unit is not a line of the request")
    siblings: list[str] = []
    for other in session["units"]:
        if other["item_id"] == item_id:
            continue
        other_line = next((item for item in request_row["items"] if item["item_id"] == other["item_id"]), None)
        if other_line is None or other_line["product_id"] != line["product_id"]:
            continue
        key = _best_closeup_key(session, other["item_id"])
        if key is not None:
            siblings.append(key)
    try:
        assess_input = AssessInput.model_validate(
            {
                "request_id": request_row["request_id"],
                "order_code": request_row["order_code"],
                "item_id": item_id,
                "group": unit["group"],
                "wrong_item_kind": unit["wrong_item_kind"],
                "product_name": unit["product_name"],
                "item_label": unit["item_label"],
                "complaint_text": line["complaint_text"],
                "damage_location_vi": unit["damage_location_vi"],
                "reference_image_keys": reference_keys[:MAX_REFERENCES],
                "sibling_closeup_keys": siblings[:MAX_SIBLINGS],
                "beats": _beats_of(session, item_id),
                "tier": tier,
            }
        )
    except ValueError as error:  # pydantic's ValidationError; its text can quote the complaint, so it is not kept
        raise _UnitError(f"the stored data does not fit AssessInput ({type(error).__name__})") from None
    return AiAssessRequest(schema_version=SCHEMA_VERSION, mode="assess", input=assess_input)


# ------------------------------------------------------------------------------------------ the call


def _assess(client: AiClient, request: AiAssessRequest) -> _Answer:
    """One `assess` call. Never raises: a failure is an `_Answer` without a verdict."""
    try:
        answer = client.assess(request)
    except AiUnavailable:
        return _Answer(None, [], "ai_unavailable")
    except Exception as error:  # noqa: BLE001  a bug in one call must not end the others
        return _Answer(None, [], f"call_failed_{type(error).__name__}")
    if isinstance(answer, AiErrorResponse):
        return _Answer(None, list(answer.error.llm_usage), f"ai_error_{answer.error.code.value}")
    usage = list(answer.llm_usage)
    if answer.request_id != request.input.request_id or answer.item_id != request.input.item_id:
        return _Answer(None, usage, "verdict_for_another_unit")
    return _Answer(answer, usage, None)


def _count_cost(usage: list[LlmUsage], shop_id: str, request_id: str) -> None:
    try:
        cost.add_usage(usage, shop_id=shop_id, request_id=request_id)
    except Exception as error:  # noqa: BLE001  the counter is lost for this call; the verdict is not
        logger.error("cost_write_failed request_id=%s type=%s", request_id, type(error).__name__)


# ------------------------------------------------------------------------------------------ the writes


def _conditional_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _write_verdict(shop_id: str, request_id: str, position: int, verdict: Verdict) -> bool | None:
    """`items[position].verdict`, `label` and `trust_score` and nothing else, only while the request is `assessing`
    and the position still holds this `item_id`. True when written; False when the request moved on (stop); None when
    the write failed for another reason (this unit has no verdict, the others go on)."""
    try:
        db.table("requests").update_item(
            Key={"shop_id": shop_id, "request_id": request_id},
            UpdateExpression=f"SET #it[{position}].#v = :v, #it[{position}].#l = :l, #it[{position}].#t = :t, "
            "updated_at = :now",
            ConditionExpression=f"#s = :assessing AND #it[{position}].item_id = :iid",
            ExpressionAttributeNames={
                "#it": "items",
                "#v": "verdict",
                "#l": "label",
                "#t": "trust_score",
                "#s": "status",
            },
            ExpressionAttributeValues={
                ":v": to_contract_json(verdict),
                ":l": verdict.label.value,
                ":t": verdict.trust_score,
                ":iid": verdict.item_id,
                ":assessing": ASSESSING,
                ":now": clock.iso_utc(clock.now()),
            },
        )
    except ClientError as error:
        if _conditional_failed(error):
            return False
        logger.error("verdict_write_failed request_id=%s type=%s", request_id, type(error).__name__)
        return None
    return True


def _close_request(
    shop_id: str,
    request_id: str,
    items: list[dict[str, Any]],
    *,
    ready: bool,
    complete_session: bool = False,
    attempts: int = 3,
) -> bool:
    """Move the request out of `assessing`. False when it was no longer `assessing` (nothing is written then).

    (P1) With `complete_session` the session (`assessing` while the first assessment ran) becomes `complete` in the same
    transaction: no extra beat was asked for, so nothing is left for the buyer to do."""
    now = clock.iso_utc(clock.now())
    names = {"#s": "status"}
    values: dict[str, Any] = {":assessing": ASSESSING, ":now": now}
    if ready:
        label, score = request_label_and_score(items)
        sets = "SET #s = :ready, #l = :label, #t = :score, assessed_at = :now, updated_at = :now"
        names |= {"#l": "label", "#t": "trust_score"}
        values |= {":ready": READY, ":label": label, ":score": score}
    else:
        sets = "SET #s = :human, updated_at = :now"
        values[":human"] = NEEDS_HUMAN
    session_rev: Any = None
    if complete_session:
        session_now = db.get_item("capture_sessions", {"request_id": request_id}, attributes=["status", "rev"])
        if session_now is None or session_now.get("status") != extra_beat.ASSESSING:
            complete_session = False  # the session was not `assessing`: leave it be
        else:
            session_rev = session_now["rev"]
    try:
        if complete_session:
            db.dynamodb_client().transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": db.table_name("requests"),
                            "Key": {"shop_id": shop_id, "request_id": request_id},
                            "UpdateExpression": sets,
                            "ConditionExpression": "#s = :assessing",
                            "ExpressionAttributeNames": names,
                            "ExpressionAttributeValues": values,
                        }
                    },
                    {
                        "Update": {
                            "TableName": db.table_name("capture_sessions"),
                            "Key": {"request_id": request_id},
                            "UpdateExpression": "SET #s = :complete ADD rev :one",
                            "ConditionExpression": "#s = :assessing AND rev = :rev",
                            "ExpressionAttributeNames": {"#s": "status"},
                            "ExpressionAttributeValues": {
                                ":complete": extra_beat.COMPLETE,
                                ":assessing": extra_beat.ASSESSING,
                                ":rev": session_rev,
                                ":one": 1,
                            },
                        }
                    },
                ]
            )
        else:
            db.table("requests").update_item(
                Key={"shop_id": shop_id, "request_id": request_id},
                UpdateExpression=sets,
                ConditionExpression="#s = :assessing",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
    except ClientError as error:
        if _conditional_failed(error) or error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
            if complete_session:
                row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id}, attributes=["status"])
                if row is not None and row.get("status") == ASSESSING and attempts > 1:  # the session moved (rev)
                    return _close_request(
                        shop_id, request_id, items, ready=ready, complete_session=True, attempts=attempts - 1
                    )
            return False
        raise
    return True


# ------------------------------------------------------------------------------------------ the run


def _budget_s(context: Any) -> float:
    """Seconds this run may spend waiting for the AI function: what Lambda has left, less a reserve."""
    remaining_ms = getattr(context, "get_remaining_time_in_millis", None)
    if callable(remaining_ms):
        return max(1.0, float(remaining_ms()) / 1000.0 - RESERVE_S)
    return DEFAULT_BUDGET_S


def _tier(row: Mapping[str, Any], settings: Settings) -> LlmTier:
    """The stored tier, or `fast` when today's cost is already over the soft cap (a stored `fast` is never raised)."""
    stored = row.get("assess_tier")
    tier = LlmTier(stored) if stored else LlmTier.fast
    if tier is LlmTier.strong and cost.soft_cap_exceeded(settings):
        return LlmTier.fast
    return tier


def _run(shop_id: str, request_id: str, context: Any, reassess_item_ids: Sequence[str] | None = None) -> str:
    settings = get_settings()
    row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id})
    if row is None or row.get("status") != ASSESSING:
        return SKIPPED
    session = db.get_item("capture_sessions", {"request_id": request_id})
    if session is None or session.get("shop_id") != shop_id:
        logger.error("pipeline_without_session request_id=%s", request_id)
        return _hand_to_seller(shop_id, request_id)
    items: list[dict[str, Any]] = [dict(item) for item in row["items"]]
    positions = {item["item_id"]: number for number, item in enumerate(items)}
    reassessing = bool(reassess_item_ids)  # (P1) the extra beat phase ended: only these lines are assessed again
    units: list[dict[str, Any]] = [
        unit for unit in session["units"] if not reassessing or unit["item_id"] in (reassess_item_ids or ())
    ]
    total = len(units)
    verdicts: dict[str, Verdict] = {}
    tier = _tier(row, settings)
    found = products.get_many(shop_id, {item["product_id"] for item in items})
    long_timeout = max(settings.ai_invoke_timeout_s, PIPELINE_AI_TIMEOUT_S)
    client = get_ai_client(replace(settings, ai_invoke_timeout_s=long_timeout))
    requests: dict[str, AiAssessRequest] = {}
    for unit in units:
        line = items[positions[unit["item_id"]]] if unit["item_id"] in positions else None
        product = None if line is None else found.get(line["product_id"])
        try:
            requests[unit["item_id"]] = build_request(
                row, session, unit, [] if product is None else list(product.get("image_keys", [])), tier
            )
        except _UnitError as error:
            logger.error("assess_input_failed request_id=%s item_id=%s reason=%s", request_id, unit["item_id"], error)

    deadline = time.monotonic() + _budget_s(context)
    slots = max(1, settings.assess_concurrency)
    executor = ThreadPoolExecutor(max_workers=slots, thread_name_prefix="assess")
    # Calls are submitted one slot at a time: a unit is only handed to the executor once the main thread has handled
    # the results of the calls that finished, so a reopened request stops the run before another call is paid for.
    waiting: deque[tuple[str, AiAssessRequest]] = deque(requests.items())
    futures: dict[Future[_Answer], str] = {}
    pending: set[Future[_Answer]] = set()
    assessed: set[str] = set()
    stopped = False

    def submit_up_to_the_limit() -> None:
        while waiting and len(pending) < slots and time.monotonic() < deadline:
            item_id, request = waiting.popleft()
            future = executor.submit(_assess, client, request)
            futures[future] = item_id
            pending.add(future)

    try:
        submit_up_to_the_limit()
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            done, still_running = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
            pending.intersection_update(still_running)
            for future in done:
                item_id = futures[future]
                answer = future.result()
                _count_cost(answer.usage, shop_id, request_id)
                if answer.verdict is None:
                    logger.error(
                        "assess_failed request_id=%s item_id=%s reason=%s", request_id, item_id, answer.failure
                    )
                    continue
                if stopped:
                    continue  # only the cost of a call that was already running is still counted
                written = _write_verdict(shop_id, request_id, positions[item_id], answer.verdict)
                if written is False:
                    stopped = True
                elif written:
                    assessed.add(item_id)
                    verdicts[item_id] = answer.verdict
                    items[positions[item_id]]["label"] = answer.verdict.label.value
                    items[positions[item_id]]["trust_score"] = answer.verdict.trust_score
            if stopped:
                waiting.clear()  # nothing more is submitted
                pending.intersection_update({future for future in pending if not future.cancel()})  # running finish
            else:
                submit_up_to_the_limit()
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    if pending or waiting:  # units still running at the deadline, and units never submitted
        logger.error("assess_timed_out request_id=%s units=%d", request_id, len(pending) + len(waiting))

    if stopped:
        return STOPPED
    failed = total - len(assessed)
    if reassessing:
        return _finish_reassessment(shop_id, request_id, items, total, failed)
    ready = failed == 0
    first_round = session.get("status") == extra_beat.ASSESSING  # (P1) the session waits for this very assessment
    if ready and first_round and settings.extra_beat_enabled:
        asked = _ask_for_extra_beats(shop_id, request_id, row, session, items, units, verdicts, client, settings)
        if asked is not None:
            return asked
    if not _close_request(shop_id, request_id, items, ready=ready, complete_session=first_round):
        return STOPPED
    if ready:
        audit.record_best_effort(
            shop_id, request_id, LogActor.system, LogAction.assessment_ready, _READY_VI.format(total=total)
        )
        return DONE
    audit.record_best_effort(
        shop_id,
        request_id,
        LogActor.system,
        LogAction.assessment_failed,
        _FAILED_VI.format(failed=failed, total=total),
    )
    return HANDED_TO_SELLER


# ------------------------------------------------------------------------------------ extra beats (P1)


def _choose_extra_beats(
    client: AiClient,
    shop_id: str,
    request_id: str,
    session: Mapping[str, Any],
    units: list[dict[str, Any]],
    verdicts: Mapping[str, Verdict],
) -> list[dict[str, Any]]:
    """Ask the AI function (`extra_beat`, no model behind it) for a beat for every line labelled `need_more_evidence`,
    in line order, numbering them after the last beat of the session. A call that fails, or answers anything but a
    beat for that line with the number it was given, leaves that line without an extra beat; the others go on."""
    entries: list[dict[str, Any]] = []
    next_index = len(session["beats"]) + 1
    for unit in units:
        item_id = unit["item_id"]
        verdict = verdicts.get(item_id)
        if verdict is None or verdict.label is not VerdictLabel.need_more_evidence:
            continue
        try:
            request = AiExtraBeatRequest(
                schema_version=SCHEMA_VERSION,
                mode="extra_beat",
                input=ExtraBeatInput.model_validate(
                    {
                        "request_id": request_id,
                        "item_id": item_id,
                        "index": next_index,
                        "product_name": unit["product_name"],
                        "item_label": unit["item_label"],
                        "group": unit["group"],
                        "wrong_item_kind": unit["wrong_item_kind"],
                        "damage_location_vi": unit["damage_location_vi"],
                        "verdict": to_contract_json(verdict),
                    }
                ),
            )
        except ValueError:  # pydantic's ValidationError; its text can quote data, so it is not kept
            logger.error("extra_beat_input_failed request_id=%s item_id=%s", request_id, item_id)
            continue
        try:
            answer = client.extra_beat(request)
        except AiUnavailable:
            logger.error("extra_beat_failed request_id=%s item_id=%s reason=ai_unavailable", request_id, item_id)
            continue
        except Exception as error:  # noqa: BLE001  a bug in one call must not end the others
            logger.error(
                "extra_beat_failed request_id=%s item_id=%s reason=call_failed_%s",
                request_id,
                item_id,
                type(error).__name__,
            )
            continue
        if isinstance(answer, AiErrorResponse):
            _count_cost(list(answer.error.llm_usage), shop_id, request_id)
            logger.error(
                "extra_beat_failed request_id=%s item_id=%s reason=%s", request_id, item_id, answer.error.code.value
            )
            continue
        _count_cost(list(answer.llm_usage), shop_id, request_id)
        beat = answer.beat
        usable = (
            answer.reason is ExtraBeatReason.ok
            and beat is not None
            and answer.target_signal is not None
            and answer.item_id == item_id
            and beat.index == next_index
            and beat.role is BeatRole.extra
            and [str(member) for member in beat.item_ids] == [item_id]
        )
        if not usable or beat is None or answer.target_signal is None:
            logger.info(
                "extra_beat_skipped request_id=%s item_id=%s reason=%s", request_id, item_id, answer.reason.value
            )
            continue
        entries.append(
            {"item_id": item_id, "target_signal": answer.target_signal.value, "beat": to_contract_json(beat)}
        )
        next_index += 1
    return entries


def _ask_for_extra_beats(
    shop_id: str,
    request_id: str,
    row: Mapping[str, Any],
    session: Mapping[str, Any],
    items: list[dict[str, Any]],
    units: list[dict[str, Any]],
    verdicts: Mapping[str, Verdict],
    client: AiClient,
    settings: Settings,
) -> str | None:
    """After the first round: invite the buyer to photograph the lines that still need evidence (api.md section 7).

    None when no invitation is made (the daily hard cap is reached, the session has under a minute left, or no line got
    a beat): the request is closed as usual. `AWAITING_EXTRA` when `extra_beat.invite` wrote the phase, `STOPPED` when
    the request is no longer `assessing` (the seller reopened it meanwhile).
    """
    if cost.hard_cap_reached(settings):
        return None
    left = datetime.fromisoformat(session["expires_at"]) - clock.now()
    if left < timedelta(seconds=extra_beat.MIN_SESSION_LEFT_S):
        return None
    entries = _choose_extra_beats(client, shop_id, request_id, session, units, verdicts)
    if not entries:
        return None
    label, score = request_label_and_score(items)
    for _ in range(_INVITE_ROUNDS):
        fresh = db.get_item("capture_sessions", {"request_id": request_id})
        if fresh is None or fresh.get("status") != extra_beat.ASSESSING:
            return None
        state = extra_beat.with_extra(fresh, entries)
        if extra_beat.invite(
            fresh, state, row["items"], label, score, capture_session.capture_summary(state), clock.now()
        ):
            return AWAITING_EXTRA
        current = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id}, attributes=["status"])
        if current is None or current.get("status") != ASSESSING:
            return STOPPED
    return None  # the session kept changing under us: close the request without the extra beat


def _finish_reassessment(shop_id: str, request_id: str, items: list[dict[str, Any]], total: int, failed: int) -> str:
    """Close the request after the lines of the extra beat phase were assessed again: it is `ready` with the label and
    score worked out from every line. A line that failed again keeps the verdict of the first round."""
    if not _close_request(shop_id, request_id, items, ready=True):
        return STOPPED
    if failed:
        audit.record_best_effort(
            shop_id,
            request_id,
            LogActor.system,
            LogAction.assessment_failed,
            _REASSESS_FAILED_VI.format(failed=failed, total=total),
        )
    else:
        audit.record_best_effort(
            shop_id, request_id, LogActor.system, LogAction.assessment_ready, _REASSESSED_VI.format(total=total)
        )
    return DONE


def _session_is_assessing(request_id: str) -> bool:
    row = db.get_item("capture_sessions", {"request_id": request_id}, attributes=["status"])
    return row is not None and row.get("status") == extra_beat.ASSESSING


def _hand_to_seller(shop_id: str, request_id: str) -> str:
    """The run crashed: do not leave the request in `assessing`. Conditional, so a finished request is untouched."""
    try:
        if not _close_request(shop_id, request_id, [], ready=False, complete_session=_session_is_assessing(request_id)):
            return STOPPED
    except Exception as error:  # noqa: BLE001  the last resort failed too: the log is all that is left
        logger.error("hand_to_seller_failed request_id=%s type=%s", request_id, type(error).__name__)
        return STOPPED
    audit.record_best_effort(shop_id, request_id, LogActor.system, LogAction.assessment_failed, _CRASHED_VI)
    return HANDED_TO_SELLER


def _reassess_ids(event: Mapping[str, Any]) -> list[str] | None:
    """`reassess_item_ids` of the event: None when absent, a list of line ids, or `ValueError` when it is not that."""
    raw = event.get("reassess_item_ids")
    if raw is None:
        return None
    if (
        not isinstance(raw, list)
        or not raw
        or any(not (isinstance(entry, str) and _ITEM_ID.fullmatch(entry)) for entry in raw)
    ):
        raise ValueError("reassess_item_ids")
    return [str(entry) for entry in raw]


def handler(event: Mapping[str, Any], context: Any) -> dict[str, str]:
    """Lambda entrypoint. `event` is `{"shop_id", "request_id"}` and (P1) `reassess_item_ids` after an extra beat phase.
    Never raises: a request must not hang in `assessing`."""
    shop_id = event.get("shop_id") if isinstance(event, Mapping) else None
    request_id = event.get("request_id") if isinstance(event, Mapping) else None
    if not (isinstance(shop_id, str) and is_shop_id(shop_id) and isinstance(request_id, str) and is_ulid(request_id)):
        logger.error("pipeline_bad_event")
        return {"result": SKIPPED}
    try:
        reassess = _reassess_ids(event)
    except ValueError:
        logger.error("pipeline_bad_event")
        return {"result": _hand_to_seller(shop_id, request_id)}  # not left in `assessing`; the seller decides
    try:
        result = _run(shop_id, request_id, context, reassess)
    except Exception as error:  # noqa: BLE001
        logger.error("pipeline_crashed request_id=%s type=%s", request_id, type(error).__name__)
        result = _hand_to_seller(shop_id, request_id)
    logger.info("pipeline_finished request_id=%s result=%s", request_id, result)
    return {"result": result}
