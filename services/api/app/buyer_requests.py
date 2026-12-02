"""Sending a refund request (docs/contracts/api.md endpoint 20 and "Gửi yêu cầu (20)").

One request holds 1 to 10 lines of one order. The steps, in the order the contract gives them:

1. the IP takes a place in the order-lookup lock BEFORE the order is read (a right code gives it back);
2. the lines are checked: a repeated `item_id` is `400`, one that is not a line of the order is `422`, one that is
   already in an open request is `409`. None of the three calls a model;
3. the daily hard cap is checked, still before any model is called;
4. one `classify` call for every line, and the answer is checked against what was asked;
5. all lines `not_verifiable`: the request is `ready`, every line `not_photo_verified`, no camera;
6. otherwise the cost is estimated and the assessment tier is chosen (`strong` while the soft cap allows it);
7. one `TransactWriteItems`: lock the lines on the order (one Update), put the request, put the capture session.

The buyer's name and email go into the `requests` row and nowhere else: not into a log, an audit line or a counter.
"""

from __future__ import annotations

import math
import secrets
from datetime import datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from app import audit, capture_session, clock, cost, crypto, db, ids, lookup_guard, orders, rate_limit
from app.ai_client import AiClient, AiUnavailable, get_ai_client
from app.config import get_settings
from app.errors import (
    ai_unavailable,
    daily_cap_reached,
    item_not_in_order,
    order_not_found,
    request_exists,
    validation_failed,
)
from app.gateway import Request, Response, session_cookie
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    AiClassifyRequest,
    AiErrorResponse,
    ApiFieldError,
    BuyerRequestCreate,
    BuyerRequestCreated,
    ClassificationItem,
    ClassifyInput,
    ClassifyItemInput,
    ClassifyResult,
    ComplaintGroup,
    LlmTier,
    LogAction,
    LogActor,
    RequestLabel,
    RequestStatus,
)
from app.session import issue
from app.signing_key import get_signing_key

SCHEMA_VERSION = "1.0"
_DUPLICATE_VI = "Mỗi sản phẩm chỉ được chọn một lần."


# ------------------------------------------------------------------------------------------- labels, costs


def item_labels(order_items: list[dict[str, Any]]) -> dict[str, str]:
    """`item_id` -> `item_label` for every line of an order. A line is one product, so the label is its name."""
    return {item["item_id"]: item["product_name"] for item in order_items}


def beat_count(photographed_items: int) -> int:
    """B = ceil(n/4) + n + 1 (api.md section 6)."""
    return math.ceil(photographed_items / 4) + photographed_items + 1


def estimate_micros(
    photographed_items: int, assess_micros: int, check_beat_micros: int, *, extra_beat: bool = False
) -> int:
    """2 x B x check_beat + n x assess; the factor 2 counts the retake of every beat.

    (P1) With the extra beat on: 2 x (B + n) x check_beat + 2 x n x assess, an extra beat (n more beats, two tries
    each) and an assessment again for every line, though in the end only a `need_more_evidence` line uses them."""
    if extra_beat:
        beats = beat_count(photographed_items) + photographed_items
        return 2 * beats * check_beat_micros + 2 * photographed_items * assess_micros
    return 2 * beat_count(photographed_items) * check_beat_micros + photographed_items * assess_micros


# ----------------------------------------------------------------------------------------------- classify


def _classify(ai: AiClient, request_id: str, row: dict[str, Any], body: BuyerRequestCreate) -> ClassifyResult:
    """One `classify` call for all the chosen lines. Any failure to get a usable answer is `502 ai_unavailable`."""
    by_id = {item["item_id"]: item for item in row["items"]}
    labels = item_labels(row["items"])
    envelope = AiClassifyRequest(
        schema_version=SCHEMA_VERSION,
        mode="classify",
        input=ClassifyInput(
            request_id=request_id,
            order_value_vnd=row["order_value_vnd"],
            items=[
                ClassifyItemInput(
                    item_id=chosen.item_id,
                    product_name=by_id[chosen.item_id]["product_name"],
                    item_label=labels[chosen.item_id],
                    complaint_text=chosen.complaint_text,
                )
                for chosen in body.items
            ],
        ),
    )
    try:
        answer = ai.classify(envelope)
    except AiUnavailable:
        raise ai_unavailable() from None
    if isinstance(answer, AiErrorResponse):
        cost.add_usage(answer.error.llm_usage)  # a failed call still cost money
        raise ai_unavailable()
    cost.add_usage(answer.classification.llm_usage)
    _check_answer(answer, [item.item_id for item in body.items])
    return answer


def _check_answer(answer: ClassifyResult, wanted_ids: list[str]) -> None:
    """The function must answer for exactly the lines asked, in order, and give a challenge exactly when one is
    needed (ai.md section 3). Anything else cannot be used, so it is the same `502` as a failed call."""
    if [item.item_id for item in answer.classification.items] != wanted_ids:
        raise ai_unavailable()
    photographed = [item for item in answer.classification.items if item.group is not ComplaintGroup.not_verifiable]
    if not photographed:
        if answer.challenge is not None:
            raise ai_unavailable()
        return
    if answer.challenge is None or len(answer.challenge.beats) != beat_count(len(photographed)):
        raise ai_unavailable()
    allowed = {item.item_id for item in photographed}
    if any(not set(beat.item_ids) <= allowed for beat in answer.challenge.beats):
        raise ai_unavailable()


# ------------------------------------------------------------------------------------------------ writing


def _unit(item_id: str, line: dict[str, Any], label: str, classified: ClassificationItem) -> dict[str, Any]:
    """What the capture session remembers about a line it photographs: names for the beat views, and what the beat checker needs."""
    kind = classified.wrong_item_kind
    return {
        "item_id": item_id,
        "product_name": line["product_name"],
        "item_label": label,
        "group": classified.group.value,
        "wrong_item_kind": None if kind is None else kind.value,
        "damage_location_vi": classified.damage_location_vi,
    }


def _quantity(line: dict[str, Any]) -> int:
    """Lines of orders made before the quantity existed have none: one unit."""
    return int(line.get("quantity", 1))


def _lock_update(shop_id: str, order_code: str, item_ids: list[str], request_id: str) -> dict[str, Any]:
    names = {f"#i{number}": item_id for number, item_id in enumerate(item_ids)}
    return {
        "Update": {
            "TableName": db.table_name("orders"),
            "Key": {"shop_id": shop_id, "order_code": order_code},
            "UpdateExpression": "SET has_requests = :true, "
            + ", ".join(f"active_requests.{name} = :rid" for name in names),
            "ConditionExpression": "attribute_exists(order_code) AND "
            + " AND ".join(f"attribute_not_exists(active_requests.{name})" for name in names),
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": {":rid": request_id, ":true": True},
        }
    }


def _cancellation_codes(error: ClientError) -> list[str]:
    reasons = error.response.get("CancellationReasons") or []
    return [str(reason.get("Code", "")) for reason in reasons]


def _write(
    shop_id: str, order_code: str, item_ids: list[str], request_row: dict[str, Any], session_row: dict[str, Any] | None
) -> None:
    transaction: list[dict[str, Any]] = [
        _lock_update(shop_id, order_code, item_ids, request_row["request_id"]),
        {
            "Put": {
                "TableName": db.table_name("requests"),
                "Item": request_row,
                "ConditionExpression": "attribute_not_exists(request_id)",
            }
        },
    ]
    if session_row is not None:
        transaction.append({"Put": {"TableName": db.table_name("capture_sessions"), "Item": session_row}})
    try:
        db.dynamodb_client().transact_write_items(TransactItems=transaction)  # type: ignore[arg-type]
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code")
        if code == "TransactionCanceledException" and _cancellation_codes(error)[:1] == ["ConditionalCheckFailed"]:
            raise request_exists() from None  # someone else took one of the lines first
        raise


# ------------------------------------------------------------------------------------------------- the route


def submit(shop_id: str, request: Request, body: BuyerRequestCreate) -> Response:
    """Endpoint 20. A daily-limit place taken on the way is given back when a later step fails (C4)."""
    holds = rate_limit.Holds()
    try:
        return _submit(shop_id, request, body, holds)
    except BaseException:
        holds.release_all()  # `503 daily_cap_reached`, `502 ai_unavailable`, a lost write, a bug: not the buyer's fault
        raise


def _submit(shop_id: str, request: Request, body: BuyerRequestCreate, holds: rate_limit.Holds) -> Response:
    settings = get_settings()
    chosen_ids = [item.item_id for item in body.items]
    repeated = [
        ApiFieldError(field=f"items.{number}.item_id", message_vi=_DUPLICATE_VI)
        for number, item_id in enumerate(chosen_ids)
        if item_id in chosen_ids[:number]
    ]
    if repeated:
        raise validation_failed(repeated)

    now_s = clock.epoch_s()
    key = get_signing_key()
    ip_hash = crypto.keyed_hash(key, lookup_guard.ip_bucket(request.client_ip))
    lookup_guard.reserve(ip_hash, now_s)
    row = orders.find_order(shop_id, orders.normalize_code(body.order_code)) if ids.is_shop_id(shop_id) else None
    if row is None:
        raise order_not_found()  # the place stays taken: a wrong code is a failure
    lookup_guard.release(ip_hash, now_s)

    line_ids = {item["item_id"] for item in row["items"]}
    if any(item_id not in line_ids for item_id in chosen_ids):
        raise item_not_in_order()
    # (F3) A line held by a capture that ran out is freed here, so the buyer sends again without a reopen.
    row = capture_session.settle_locks(row, only=chosen_ids)
    if any(item_id in (row.get("active_requests") or {}) for item_id in chosen_ids):
        raise request_exists()
    holds.reserve(rate_limit.REQUESTS, ip_hash, settings.rate_requests_per_ip_day, now_s)  # 429 rate_limited
    # A shop at its daily limit of capture sessions is refused before the model is called (it is taken for real
    # below, once the answer says the request has a capture).
    rate_limit.check(rate_limit.SESSIONS, shop_id, settings.rate_sessions_per_shop_day, now_s)
    if cost.hard_cap_reached(settings):
        raise daily_cap_reached()

    request_id = ids.new_ulid(int(clock.now().timestamp() * 1000))
    answer = _classify(get_ai_client(settings), request_id, row, body)
    classified = {item.item_id: item for item in answer.classification.items}
    photographed = [item_id for item_id in chosen_ids if classified[item_id].group is not ComplaintGroup.not_verifiable]
    capture_required = bool(photographed)
    if capture_required:
        holds.reserve(rate_limit.SESSIONS, shop_id, settings.rate_sessions_per_shop_day, now_s)

    created = clock.now()
    created_at = clock.iso_utc(created)
    by_line = {item["item_id"]: item for item in row["items"]}
    labels = item_labels(row["items"])
    status = RequestStatus.capturing if capture_required else RequestStatus.ready
    assess_tier: LlmTier | None = None
    estimate: int | None = None
    if capture_required:
        strong_estimate = estimate_micros(
            len(photographed),
            settings.cost_est_assess_strong_micros,
            settings.cost_est_check_beat_micros,
            extra_beat=settings.extra_beat_enabled,
        )
        assess_tier = cost.choose_tier(strong_estimate, settings)
        estimate = (
            strong_estimate
            if assess_tier is LlmTier.strong
            else estimate_micros(
                len(photographed),
                settings.cost_est_assess_fast_micros,
                settings.cost_est_check_beat_micros,
                extra_beat=settings.extra_beat_enabled,
            )
        )

    request_row: dict[str, Any] = {
        "shop_id": shop_id,
        "request_id": request_id,
        "order_code": row["order_code"],
        "buyer_name": body.buyer_name,
        "buyer_email": body.buyer_email,
        "client_ip_hash": ip_hash,
        "items": [
            {
                "item_id": item_id,
                "product_id": by_line[item_id]["product_id"],
                "product_name": by_line[item_id]["product_name"],
                "price_vnd": by_line[item_id]["price_vnd"],
                "quantity": _quantity(by_line[item_id]),
                "line_value_vnd": by_line[item_id]["price_vnd"] * _quantity(by_line[item_id]),
                "complaint_text": complaint.complaint_text,
                "classification": to_contract_json(classified[item_id]),
                "verdict": None,
                "label": None
                if classified[item_id].group is not ComplaintGroup.not_verifiable
                else RequestLabel.not_photo_verified.value,
                "trust_score": None,
                "decision": None,
            }
            for item_id, complaint in zip(chosen_ids, body.items, strict=True)
        ],
        "classification_source": answer.classification.source.value,
        "prompt_version": answer.classification.prompt_version,
        "status": status.value,
        "label": None if capture_required else RequestLabel.not_photo_verified.value,
        "trust_score": None,
        "assess_tier": None if assess_tier is None else assess_tier.value,
        "cost_estimate_micros": estimate,
        # What the `classify` call cost; `cost.add_usage` adds the beat checks and the assessments later (A6b2).
        "llm_cost_micros": cost.usage_micros(answer.classification.llm_usage),
        "llm_calls": len(answer.classification.llm_usage),
        "capture": [],
        "frames_deleted": False,
        "is_sample": False,
        "created_at": created_at,
        "updated_at": created_at,
        "capture_expires_at": None,
        "assessed_at": None,
    }

    session_row: dict[str, Any] | None = None
    cookies: list[str] = []
    expires_at: datetime | None = None
    if capture_required and answer.challenge is not None:
        dev = secrets.token_urlsafe(16)
        units = [_unit(item_id, by_line[item_id], labels[item_id], classified[item_id]) for item_id in photographed]
        session_row = capture_session.new_session_row(
            shop_id, request_id, to_contract_json(answer.challenge), units, dev, created
        )
        expires_at = created + timedelta(seconds=capture_session.SESSION_TTL_S)
        request_row["capture_expires_at"] = clock.iso_utc(expires_at)
        cookie_value = issue(
            "buyer",
            {"shop_id": shop_id, "request_id": request_id, "dev": dev},
            ttl_s=capture_session.SESSION_TTL_S,
            key=key,
            now_s=int(created.timestamp()),
        )
        cookies.append(
            session_cookie(
                capture_session.BUYER_COOKIE,
                cookie_value,
                path=capture_session.BUYER_COOKIE_PATH,
                max_age_s=capture_session.SESSION_TTL_S,
            )
        )

    _write(shop_id, row["order_code"], chosen_ids, request_row, session_row)

    audit.record_best_effort(
        shop_id,
        request_id,
        LogActor.buyer,
        LogAction.request_created,
        f"Người mua gửi yêu cầu cho {len(chosen_ids)} sản phẩm.",
    )
    audit.record_best_effort(
        shop_id,
        request_id,
        LogActor.system,
        LogAction.request_classified,
        f"Đã phân loại {len(chosen_ids)} sản phẩm: {len(photographed)} sản phẩm cần chụp ảnh, "
        f"{len(chosen_ids) - len(photographed)} sản phẩm chưa xác thực bằng ảnh.",
    )
    result = BuyerRequestCreated(capture_required=capture_required, capture_expires_at=expires_at)
    return Response.json(result, 201, cookies=cookies)
