"""`PipelineFunction`: the assessment of a request (docs/contracts/api.md section 7, ai.md section 6).

The API starts this handler with `{"shop_id", "request_id"}` when the buyer's last beat is done (`pipeline_trigger`).
For every photographed unit (group (a) or (b)) it builds an `AssessInput` from `capture_sessions`, calls the AI function
in `assess` mode (at most `ASSESS_CONCURRENCY` calls at a time) and writes the verdict of each unit as soon as it is
there. Then it closes the request:

- every unit has a verdict: the request gets its worst label and lowest score, `assessed_at` and `status: ready`;
- a unit failed (the AI function was unreachable, answered with an error or an unusable verdict, or ran out of time):
  that unit has no verdict, the others keep theirs, and the request becomes `needs_human`;
- the seller reopened the request meanwhile: the pipeline stops and writes nothing more.

Every write to `requests` is conditional on `status = assessing`, so a request that is `ready`, `needs_human` or
`reopened` is never changed, and a second call for such a request does nothing (no model call). The cost of every
call, a failed one included (`error.llm_usage`), goes to the daily counter. Beat data is read from
`capture_sessions.beats[].attempts[]`; `requests.capture` is a summary for the conclusion page and is not touched.

Nothing here logs a name, an email, a complaint or an S3 key: only ids, counts and exception types.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from typing import Any

from botocore.exceptions import ClientError

from app import audit, clock, cost, db, products
from app.ai_client import AiClient, AiUnavailable, get_ai_client
from app.config import Settings, get_settings
from app.ids import is_shop_id, is_ulid
from app.inbox import request_label_and_score
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiAssessRequest,
    AiErrorResponse,
    AssessInput,
    LlmTier,
    LlmUsage,
    LogAction,
    LogActor,
    Verdict,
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

_FAILED_VI = "Thẩm định chưa xong ở {failed} trong {total} món. Người bán xem và quyết định."
_READY_VI = "Đã thẩm định xong {total} món."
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
    """The beats of one unit: the overview of its group, its own closeup, and the rotate beat if it is the unit's."""
    beats: list[dict[str, Any]] = []
    for planned, state in zip(session["challenge"]["beats"], session["beats"], strict=True):
        role, members = planned["role"], planned["item_ids"]
        mine = (role == "overview" and item_id in members) or (role in ("closeup", "rotate") and members == [item_id])
        if not mine:
            continue
        beats.append(
            {
                "index": state["index"],
                "role": role,
                "template_id": planned["template_id"],
                "status": state["status"],
                # An attempt without an outcome is one that never closed; the contract has no place for it.
                "attempts": [_assess_attempt(a) for a in state["attempts"] if a.get("outcome") is not None],
            }
        )
    return beats


def _best_closeup_key(session: Mapping[str, Any], item_id: str) -> str | None:
    """The best frame of the closeup of `item_id`: the frame `check_beat` chose in the attempt that passed."""
    for planned, state in zip(session["challenge"]["beats"], session["beats"], strict=True):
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


def _close_request(shop_id: str, request_id: str, items: list[dict[str, Any]], *, ready: bool) -> bool:
    """Move the request out of `assessing`. False when it was no longer `assessing` (nothing is written then)."""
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
    try:
        db.table("requests").update_item(
            Key={"shop_id": shop_id, "request_id": request_id},
            UpdateExpression=sets,
            ConditionExpression="#s = :assessing",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
    except ClientError as error:
        if _conditional_failed(error):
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


def _run(shop_id: str, request_id: str, context: Any) -> str:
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
    units: list[dict[str, Any]] = session["units"]
    total = len(units)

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
    executor = ThreadPoolExecutor(max_workers=settings.assess_concurrency, thread_name_prefix="assess")
    futures: dict[Future[_Answer], str] = {
        executor.submit(_assess, client, request): item_id for item_id, request in requests.items()
    }
    pending = set(futures)
    assessed: set[str] = set()
    stopped = False
    try:
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            done, pending = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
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
                    items[positions[item_id]]["label"] = answer.verdict.label.value
                    items[positions[item_id]]["trust_score"] = answer.verdict.trust_score
            if stopped:
                pending = {future for future in pending if not future.cancel()}  # running calls finish, for their cost
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    if pending:
        logger.error("assess_timed_out request_id=%s units=%d", request_id, len(pending))

    if stopped:
        return STOPPED
    failed = total - len(assessed)
    ready = failed == 0
    if not _close_request(shop_id, request_id, items, ready=ready):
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


def _hand_to_seller(shop_id: str, request_id: str) -> str:
    """The run crashed: do not leave the request in `assessing`. Conditional, so a finished request is untouched."""
    try:
        if not _close_request(shop_id, request_id, [], ready=False):
            return STOPPED
    except Exception as error:  # noqa: BLE001  the last resort failed too: the log is all that is left
        logger.error("hand_to_seller_failed request_id=%s type=%s", request_id, type(error).__name__)
        return STOPPED
    audit.record_best_effort(shop_id, request_id, LogActor.system, LogAction.assessment_failed, _CRASHED_VI)
    return HANDED_TO_SELLER


def handler(event: Mapping[str, Any], context: Any) -> dict[str, str]:
    """Lambda entrypoint. `event` is `{"shop_id", "request_id"}`. Never raises: a request must not hang in `assessing`."""
    shop_id = event.get("shop_id") if isinstance(event, Mapping) else None
    request_id = event.get("request_id") if isinstance(event, Mapping) else None
    if not (isinstance(shop_id, str) and is_shop_id(shop_id) and isinstance(request_id, str) and is_ulid(request_id)):
        logger.error("pipeline_bad_event")
        return {"result": SKIPPED}
    try:
        result = _run(shop_id, request_id, context)
    except Exception as error:  # noqa: BLE001
        logger.error("pipeline_crashed request_id=%s type=%s", request_id, type(error).__name__)
        result = _hand_to_seller(shop_id, request_id)
    logger.info("pipeline_finished request_id=%s result=%s", request_id, result)
    return {"result": result}
