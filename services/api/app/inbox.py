"""The seller's request inbox (docs/contracts/api.md section 5, endpoints 13 to 16; data.md `requests`, `audit_log`).

- `list_requests` (13): the inbox, one summary per request, risk first; with `order_code=` the requests of one order,
  newest first.
- `detail` (14): the conclusion page, with a fresh 15 minute presigned URL for every image.
- `decide` (15): the seller's decision per item; items left out of the body keep their decision.
- `reopen` (16): one `TransactWriteItems` that marks the request `reopened` and frees its order lines.

Every function takes the `shop_id` of the signed seller cookie and reads and writes under it only. A request of another
shop is `404 not_found`, the same answer as a request that does not exist. Nothing here logs a name, an email or a
complaint, and the audit text never holds one.

Stored shape, beyond data.md: `capture[].attempts[].frames[]` holds `{"frame_index", "s3_key"}` where the contract
view holds `{"frame_index", "url"}` (data.md: "S3 key instead of a URL").
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app import (
    accounts,
    audit,
    capture_session,
    clock,
    db,
    decision_email,
    extra_beat,
    ids,
    mailer,
    media,
    orders,
    products,
)
from app.errors import HttpError, already_decided, validation_failed
from app.replies import drafts_for_seller
from app.schemas.generated import (
    ApiErrorCode,
    ApiFieldError,
    BuyerContact,
    CaptureBeatView,
    ClassificationSource,
    DecisionEmailErrorCode,
    DecisionEmailStatus,
    DecisionEmailView,
    DecisionRequest,
    DecisionView,
    EvidenceImageView,
    ExtraBeatView,
    LogAction,
    LogActor,
    LogEntry,
    ProductImage,
    RequestDetail,
    RequestItemSummary,
    RequestItemView,
    RequestLabel,
    RequestList,
    RequestOrderView,
    RequestStatus,
    RequestSummary,
    SellerDecision,
    Verdict,
)

MAX_LISTED_REQUESTS = 500  # the inbox is not paged: the newest 500 requests that match
_DECIDE_ROUNDS = 3  # (P1) tries of a decision on an `awaiting_extra` request that keeps losing to another writer
_DECIDABLE = ("ready", "needs_human")
_GROUP_C = "not_verifiable"
_MAX_REFERENCE_IMAGES = 3

# Worst label first (api.md section 5, inbox).
_LABEL_RANK: dict[str, int] = {
    RequestLabel.suspected_fake.value: 0,
    RequestLabel.need_more_evidence.value: 1,
    RequestLabel.not_photo_verified.value: 2,
    RequestLabel.trusted.value: 3,
}
# Order of the inbox: `needs_human`, then a finished request by its label, then the unfinished ones by status.
_SORT_NEEDS_HUMAN = 0
_SORT_LABEL_BASE = 1  # 1..4: the four labels, worst first
_SORT_OTHER_STATUS: dict[str, int] = {
    RequestStatus.assessing.value: 5,
    RequestStatus.awaiting_extra.value: 6,
    RequestStatus.capturing.value: 7,
    RequestStatus.capture_expired.value: 8,
    RequestStatus.reopened.value: 9,
}
_NO_SCORE = 101  # a request without a score sorts after every score

_DECISION_VI: dict[str, str] = {
    SellerDecision.refund.value: "Hoàn tiền",
    SellerDecision.reject.value: "Từ chối",
    SellerDecision.request_more_evidence.value: "Xin thêm bằng chứng",
}
_OPENED_VI = "Sản phẩm được mở lại để người mua gửi yêu cầu mới."


# ------------------------------------------------------------------------------------------------ errors


def request_not_found() -> HttpError:
    """404 for a request that does not exist and for one of another shop alike."""
    return HttpError(404, ApiErrorCode.not_found, "Không tìm thấy yêu cầu hoàn hàng này.")


def invalid_state(message_vi: str) -> HttpError:
    return HttpError(409, ApiErrorCode.invalid_state, message_vi)


# ----------------------------------------------------------------------------------- labels and scores


def item_label(item: Mapping[str, Any]) -> str | None:
    """The label of one item. A group (c) item is always `not_photo_verified` (AGENTS.md rule 3)."""
    if _group(item) == _GROUP_C:
        return RequestLabel.not_photo_verified.value
    label = item.get("label")
    return str(label) if label else None


def item_quantity(item: Mapping[str, Any]) -> int:
    """The units of the order line when the request was sent. A row from before quantities holds one unit."""
    quantity = item.get("quantity")
    return 1 if quantity is None else int(quantity)


def item_line_value(item: Mapping[str, Any]) -> int:
    """The value of the order line when the request was sent: `price_vnd` x `quantity`, as the row copied it."""
    value = item.get("line_value_vnd")
    return int(item["price_vnd"]) * item_quantity(item) if value is None else int(value)


def item_score(item: Mapping[str, Any]) -> int | None:
    """The score of one item. A group (c) item has none, whatever the row holds."""
    if _group(item) == _GROUP_C or item.get("trust_score") is None:
        return None
    return int(item["trust_score"])


def request_label_and_score(items: Sequence[Mapping[str, Any]]) -> tuple[str | None, int | None]:
    """The worst label of the items and the lowest score among the items that have one.

    Both are None until every item has a label. The score is None when no item has one (all group (c)).
    """
    labels = [item_label(item) for item in items]
    if not labels or any(label is None for label in labels):
        return None, None
    worst = min((str(label) for label in labels), key=lambda label: _LABEL_RANK[label])
    scores = [score for score in (item_score(item) for item in items) if score is not None]
    return worst, (min(scores) if scores else None)


def _group(item: Mapping[str, Any]) -> str:
    return str((item.get("classification") or {}).get("group", ""))


# ---------------------------------------------------------------------------------------- the inbox (13)


def _validated_filters(label: str | None, status: str | None) -> None:
    problems: list[ApiFieldError] = []
    if label is not None and label not in _LABEL_RANK:
        problems.append(ApiFieldError(field="label", message_vi="Nhãn không nằm trong các lựa chọn cho phép."))
    if status is not None and status not in {entry.value for entry in RequestStatus}:
        problems.append(ApiFieldError(field="status", message_vi="Trạng thái không nằm trong các lựa chọn cho phép."))
    if problems:
        raise validation_failed(problems)


def _matches(row: Mapping[str, Any], label: str | None, status: str | None, *, of_order: bool = False) -> bool:
    if status is not None and row.get("status") != status:
        return False
    items: list[dict[str, Any]] = row.get("items", [])
    if label is None:
        # Without `order_code=` the default inbox hides a request that has only group (c) items.
        return of_order or any(_group(item) != _GROUP_C for item in items)
    return any(item_label(item) == label for item in items)


def _sort_rank(status: str, label: str | None) -> int:
    if status == RequestStatus.needs_human.value:
        return _SORT_NEEDS_HUMAN
    if status == RequestStatus.ready.value:
        # `ready` without a label cannot be placed by risk: it needs a person to look at it.
        return _SORT_NEEDS_HUMAN if label is None else _SORT_LABEL_BASE + _LABEL_RANK[label]
    if status == RequestStatus.awaiting_extra.value and label is not None:
        # (P1) It already has the label of the first assessment: it sorts by that, like a `ready` request.
        return _SORT_LABEL_BASE + _LABEL_RANK[label]
    return _SORT_OTHER_STATUS.get(status, _SORT_LABEL_BASE + len(_LABEL_RANK))


def _decision_value(item: Mapping[str, Any]) -> SellerDecision | None:
    decision = item.get("decision")
    return SellerDecision(decision["decision"]) if decision else None


def _summary(row: dict[str, Any], label: str | None, score: int | None) -> RequestSummary:
    items = row["items"]
    return RequestSummary(
        request_id=row["request_id"],
        created_at=row["created_at"],
        order_code=row["order_code"],
        items=[
            RequestItemSummary(
                item_id=item["item_id"],
                product_id=item["product_id"],
                product_name=item["product_name"],
                price_vnd=item["price_vnd"],
                quantity=item_quantity(item),
                line_value_vnd=item_line_value(item),
                group=item["classification"]["group"],
                label=item_label(item),
                trust_score=item_score(item),
                decision=_decision_value(item),
            )
            for item in items
        ],
        status=row["status"],
        label=label,
        trust_score=score,
        product_mismatch=any(bool((item.get("classification") or {}).get("product_mismatch")) for item in items),
        is_sample=bool(row.get("is_sample", False)),
    )


def _settled(row: dict[str, Any], now: datetime) -> dict[str, Any]:
    """The row after the deadline checks every seller read makes first: the extra beat phase (P1) and the 30 minutes
    of the capture (F3). The two apply to different statuses (`awaiting_extra`, `capturing`)."""
    if extra_beat.request_due(row, now):
        return extra_beat.settle_request(row, now)
    if capture_session.request_due(row, now):
        return capture_session.expire_if_due(row, now)
    return row


def list_requests(
    shop_id: str, *, label: str | None = None, status: str | None = None, order_code: str | None = None
) -> RequestList:
    """Endpoint 13: the newest 500 matching requests of the shop, riskiest first.

    An empty `label`, `status` or `order_code` (`?label=&status=`) is the same as not passing it. With `order_code=`
    (normalized like an order code) only the requests of that order are listed, every one of them (also those with
    only group (c) items), newest first. No such order is an empty list, not an error.
    """
    label = label or None
    status = status or None
    code = orders.normalize_code(order_code) if order_code and order_code.strip() else None
    _validated_filters(label, status)
    rows = db.query_by_shop("requests", shop_id, newest_first=True)
    if code is not None:
        rows = [row for row in rows if row.get("order_code") == code]
    now = clock.now()
    # (P1) Every read ends an extra beat phase that ran out of time before the row is looked at, and (F3) a capture
    # that ran out of its 30 minutes.
    rows = [_settled(row, now) for row in rows]
    matching = [row for row in rows if _matches(row, label, status, of_order=code is not None)][:MAX_LISTED_REQUESTS]
    ranked: list[tuple[dict[str, Any], str | None, int | None]] = []
    for row in matching:
        request_label, score = request_label_and_score(row["items"])
        ranked.append((row, request_label, score))
    # Newest first is the base order (the query already gives it); the sort is stable, so ties keep it.
    if code is None:
        ranked.sort(
            key=lambda entry: (
                _sort_rank(entry[0]["status"], entry[1]),
                _NO_SCORE if entry[2] is None else entry[2],
            )
        )
    return RequestList(items=[_summary(row, request_label, score) for row, request_label, score in ranked])


# ------------------------------------------------------------------------------------ the detail (14)


def _owned_key(key: str, shop_id: str, request_id: str) -> bool:
    """Whether a stored S3 key belongs to this shop (or is shared sample data). A foreign key is never presigned."""
    return key.startswith((f"references/{shop_id}/", f"frames/{shop_id}/{request_id}/", "samples/"))


def _evidence_images(
    verdict: Verdict | None, shop_id: str, request_id: str, *, frames_deleted: bool
) -> list[EvidenceImageView]:
    if verdict is None:
        return []
    views: list[EvidenceImageView] = []
    for image in verdict.evidence_images:
        if not _owned_key(image.s3_key, shop_id, request_id):
            continue
        if frames_deleted and image.s3_key.startswith("frames/"):
            continue
        views.append(EvidenceImageView(slot=image.slot, url=media.presign_get(image.s3_key)))
    return views


def _reference_images(product: Mapping[str, Any] | None) -> list[ProductImage]:
    if product is None:
        return []
    pairs = list(zip(product.get("image_ids", []), product.get("image_keys", []), strict=False))
    return [ProductImage(image_id=image_id, url=media.presign_get(key)) for image_id, key in pairs][
        :_MAX_REFERENCE_IMAGES
    ]


def _capture_views(
    capture: Iterable[Mapping[str, Any]], shop_id: str, request_id: str, *, frames_deleted: bool
) -> list[CaptureBeatView]:
    views: list[CaptureBeatView] = []
    for beat in capture:
        attempts: list[dict[str, Any]] = []
        for attempt in beat.get("attempts", []):
            frames = [
                {"frame_index": frame["frame_index"], "url": media.presign_get(frame["s3_key"])}
                for frame in attempt.get("frames", [])
                if not frames_deleted and _owned_key(str(frame.get("s3_key", "")), shop_id, request_id)
            ]
            attempts.append({**attempt, "frames": frames})
        views.append(CaptureBeatView.model_validate({**beat, "attempts": attempts}))
    return views


def _log_entries(request_id: str) -> list[LogEntry]:
    """The audit log of a request, oldest first (data.md `audit_log`)."""
    entries: list[dict[str, Any]] = []
    params: dict[str, Any] = {
        "KeyConditionExpression": Key("request_id").eq(request_id),
        "ScanIndexForward": True,
        "ConsistentRead": True,
    }
    while True:
        page = db.table("audit_log").query(**params)
        entries.extend(db.decimals_to_int(dict(entry)) for entry in page.get("Items", []))
        last = page.get("LastEvaluatedKey")
        if not last:
            break
        params["ExclusiveStartKey"] = last
    return [
        LogEntry(at=entry["at"], actor=entry["actor"], action=entry["action"], detail_vi=entry.get("detail_vi"))
        for entry in entries
    ]


def _load(shop_id: str, request_id: str) -> dict[str, Any]:
    row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id})
    if row is None:
        raise request_not_found()
    # (P1) past `extra_deadline_at` the phase ends before the row is used; (F3) so does a capture past its 30 minutes
    return _settled(row, clock.now())


def _verdict_for_seller(stored: dict[str, Any], shop_id: str) -> Verdict:
    """The verdict with the shop link added to its reply drafts; the stored verdict is not changed (C2g)."""
    return Verdict.model_validate({**stored, "reply_drafts": drafts_for_seller(stored.get("reply_drafts"), shop_id)})


def _detail_of(shop_id: str, row: dict[str, Any]) -> RequestDetail:
    request_id: str = row["request_id"]
    frames_deleted = bool(row.get("frames_deleted", False))
    stored_items: list[dict[str, Any]] = row["items"]
    found = products.get_many(shop_id, {item["product_id"] for item in stored_items})
    order = db.get_item("orders", {"shop_id": shop_id, "order_code": row["order_code"]}, attributes=["order_value_vnd"])
    order_value = order["order_value_vnd"] if order is not None else sum(item_line_value(item) for item in stored_items)
    label, score = request_label_and_score(stored_items)

    items: list[RequestItemView] = []
    for item in stored_items:
        verdict = _verdict_for_seller(item["verdict"], shop_id) if item.get("verdict") else None
        decision = item.get("decision")
        view = RequestItemView(
            item_id=item["item_id"],
            product_id=item["product_id"],
            product_name=item["product_name"],
            price_vnd=item["price_vnd"],
            quantity=item_quantity(item),
            line_value_vnd=item_line_value(item),
            reference_images=_reference_images(found.get(item["product_id"])),
            complaint_text=item["complaint_text"],
            classification=item["classification"],
            verdict=verdict,
            label=item_label(item),
            trust_score=item_score(item),
            evidence_images=_evidence_images(verdict, shop_id, request_id, frames_deleted=frames_deleted),
            decision=DecisionView.model_validate(decision) if decision else None,
            # (P1) only a line that was asked for an extra beat has one; the field is left out of the answer otherwise
            **({"extra_beat": ExtraBeatView.model_validate(item["extra"])} if item.get("extra") else {}),
        )
        items.append(view)
    awaiting = row["status"] == RequestStatus.awaiting_extra.value
    return RequestDetail(
        request_id=request_id,
        created_at=row["created_at"],
        status=row["status"],
        label=label,
        trust_score=score,
        is_sample=bool(row.get("is_sample", False)),
        order=RequestOrderView(order_code=row["order_code"], order_value_vnd=order_value),
        buyer=BuyerContact(full_name=row["buyer_name"], email=row["buyer_email"]),
        classification_source=ClassificationSource(row.get("classification_source", "model")),
        items=items,
        capture=_capture_views(row.get("capture", []), shop_id, request_id, frames_deleted=frames_deleted),
        frames_deleted=frames_deleted,
        log=_log_entries(request_id),
        **({"extra_deadline_at": row.get("extra_deadline_at")} if awaiting else {}),
        **({"emails": emails} if (emails := _email_views(row)) else {}),
    )


def detail(shop_id: str, request_id: str) -> RequestDetail:
    """Endpoint 14. A malformed id cannot exist, so DynamoDB is not asked."""
    if not ids.is_ulid(request_id):
        raise request_not_found()
    return _detail_of(shop_id, _load(shop_id, request_id))


# --------------------------------------------------------------------------------------------- audit


def _conditional_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


# ------------------------------------------------------------------------------ decision emails (E2)

MAX_EMAILS = 20  # data.md: the item stays under 400 KB; the oldest record is dropped beyond this
_LIMIT_VI = "Đã chạm giới hạn email hôm nay."
_UNSENT_VI = "Chưa gửi được email. Nội dung vẫn lưu ở đây."
_NOT_SENT_VI = "Chế độ thử: email không được gửi."
_ERROR_VI: dict[str, str] = {
    DecisionEmailErrorCode.rate_limited_shop.value: _LIMIT_VI,
    DecisionEmailErrorCode.rate_limited_recipient.value: _LIMIT_VI,
    DecisionEmailErrorCode.smtp_auth.value: _UNSENT_VI,
    DecisionEmailErrorCode.smtp_unavailable.value: _UNSENT_VI,
    DecisionEmailErrorCode.smtp_rejected.value: _UNSENT_VI,
}


@dataclass(frozen=True, slots=True)
class _EmailWrite:
    """What the write of a decision adds so that the email record is saved in the same write (api.md step 1)."""

    record: dict[str, Any]
    sets: list[str]
    names: dict[str, str]
    values: dict[str, Any]
    conditions: list[str] = field(default_factory=list)


def _plan_email(
    row: Mapping[str, Any], body: DecisionRequest, shop_name: str, shop_url: str, decided_at: str
) -> _EmailWrite:
    """The `pending` email record of this round, composed from `row` as it was just read, and the clauses that add it.

    `decision_rounds` goes up by one under a condition on the value that was read (`attribute_not_exists` when the
    row has none), so two decisions at once never get one `round`. With 20 records the oldest is dropped; the whole
    list is then written again, so every record still `pending` when read is a condition too: a result that is
    arriving must not be overwritten.
    """
    stored_items: list[dict[str, Any]] = row["items"]
    position = {item["item_id"]: index for index, item in enumerate(stored_items)}
    entries = sorted(body.items, key=lambda entry: position[entry.item_id])  # the order of the order lines
    lines = [
        decision_email.DecidedLine(
            product_name=str(stored_items[position[entry.item_id]]["product_name"]),
            quantity=item_quantity(stored_items[position[entry.item_id]]),
            line_value_vnd=item_line_value(stored_items[position[entry.item_id]]),
            decision=entry.decision,
        )
        for entry in entries
    ]
    updated = any(stored_items[position[entry.item_id]].get("decision") for entry in entries)
    subject, body_text = decision_email.compose(shop_name, shop_url, lines, updated=updated)
    seen = row.get("decision_rounds")
    round_number = (0 if seen is None else int(seen)) + 1
    record: dict[str, Any] = {
        "email_id": f"{row['request_id']}-{round_number}",
        "round": round_number,
        "created_at": decided_at,
        "item_ids": [entry.item_id for entry in entries],
        "subject": subject,
        "body_text": body_text,
        "status": DecisionEmailStatus.pending.value,
        "error_code": None,
        "attempts": 0,
        "sent_at": None,
    }
    names = {"#dr": "decision_rounds", "#em": "emails"}
    values: dict[str, Any] = {":em_round": round_number}
    conditions: list[str]
    if seen is None:
        conditions = ["attribute_not_exists(#dr)"]
    else:
        conditions = ["#dr = :em_seen"]
        values[":em_seen"] = int(seen)
    sets = ["#dr = :em_round"]
    stored_emails: list[dict[str, Any]] = list(row.get("emails") or [])
    if len(stored_emails) < MAX_EMAILS:
        sets.append("#em = list_append(if_not_exists(#em, :em_none), :em_new)")
        values[":em_none"] = []
        values[":em_new"] = [record]
    else:
        sets.append("#em = :em_all")
        values[":em_all"] = [*stored_emails[len(stored_emails) - MAX_EMAILS + 1 :], record]
        for index, stored in enumerate(stored_emails):
            if stored.get("status") == DecisionEmailStatus.pending.value:
                values[f":em_id{index}"] = stored["email_id"]
                values[":em_pending"] = DecisionEmailStatus.pending.value
                conditions.append(f"#em[{index}].email_id = :em_id{index} AND #em[{index}].#st = :em_pending")
                names["#st"] = "status"
    return _EmailWrite(record=record, sets=sets, names=names, values=values, conditions=conditions)


def _email_views(row: Mapping[str, Any]) -> list[DecisionEmailView]:
    """The email records of a row as the contract shows them. A record `pending` for more than 2 minutes is read as
    `failed` with `smtp_unavailable` (the function died in between); nothing is written back (data.md)."""
    now = clock.now()
    views: list[DecisionEmailView] = []
    for record in row.get("emails") or []:
        status = str(record["status"])
        error_code = record.get("error_code")
        created = datetime.fromisoformat(str(record["created_at"]))
        if status == DecisionEmailStatus.pending.value and now - created > timedelta(
            seconds=mailer.PENDING_EXPIRES_AFTER_S
        ):
            status, error_code = DecisionEmailStatus.failed.value, DecisionEmailErrorCode.smtp_unavailable.value
        if status == DecisionEmailStatus.not_sent.value:
            error_vi: str | None = _NOT_SENT_VI
        elif status == DecisionEmailStatus.failed.value:
            error_vi = _ERROR_VI.get(str(error_code), _UNSENT_VI)
        else:
            error_vi = None
        views.append(
            DecisionEmailView(
                email_id=record["email_id"],
                created_at=record["created_at"],
                item_ids=record["item_ids"],
                status=DecisionEmailStatus(status),
                error_vi=error_vi,
                subject=record["subject"],
                body_text=record["body_text"],
                sent_at=record.get("sent_at"),
            )
        )
    return views


# ----------------------------------------------------------------------------------------- decide (15)


def decide(shop_id: str, request_id: str, body: DecisionRequest) -> RequestDetail:
    """Endpoint 15: record the seller's decision for each item in the body.

    `400 validation_failed` for an `item_id` that repeats or is not in the request; `409 invalid_state` unless the
    request is `ready` or `needs_human`. All decisions are one `SET items[n].decision, ...` in a single UpdateItem,
    conditional on the status and on each position still holding its `item_id`: they are written together or not at
    all, items left out of the body keep their decision, and a request that was reopened a moment ago is not changed.

    (F5) An item is decided once. A body with any item that already has a decision is `409 already_decided` as a
    whole: nothing is written and no email is made. The write is also conditional on
    `attribute_not_exists(items[n].decision)` (or a NULL there) for each item, so two calls racing for one item have
    one winner; the loser reads the row again and answers `already_decided` (or `invalid_state` when the status
    changed). Starting again is the reopening (16).

    (C2h) An item decided `request_more_evidence` is opened for the buyer: its `active_requests.<item_id>` is removed
    in the same transaction, only while it still points at this request. The status of the request does not change.
    """
    if not ids.is_ulid(request_id):
        raise request_not_found()
    row = _load(shop_id, request_id)
    stored_items: list[dict[str, Any]] = row["items"]
    position = {item["item_id"]: index for index, item in enumerate(stored_items)}
    problems: list[ApiFieldError] = []
    seen: set[str] = set()
    for number, entry in enumerate(body.items):
        if entry.item_id in seen:
            problems.append(ApiFieldError(field=f"items.{number}.item_id", message_vi="Sản phẩm này bị lặp lại."))
        elif entry.item_id not in position:
            problems.append(ApiFieldError(field=f"items.{number}.item_id", message_vi="Sản phẩm này không thuộc yêu cầu."))
        seen.add(entry.item_id)
    if problems:
        raise validation_failed(problems)
    # (P1) By the row, not by the switch: a phase that already began (`extra_deadline_at` is set) always ends.
    awaiting = row["status"] == RequestStatus.awaiting_extra.value and bool(row.get("extra_deadline_at"))
    if row["status"] not in _DECIDABLE and not awaiting:
        raise invalid_state("Yêu cầu này chưa có kết luận để quyết định. Bạn quay lại khi kết luận đã sẵn sàng.")

    started_at = mailer.monotonic()
    decided_at = clock.iso_utc(clock.now())
    # (E2) The shop name and link go into the email composed with the decision (api.md "Email quyết định").
    profile = accounts.profile_for_shop(shop_id)

    def plan_email(current: Mapping[str, Any]) -> _EmailWrite:
        return _plan_email(current, body, profile.shop_name, profile.shop_url, decided_at)

    def ensure_undecided(current: Mapping[str, Any]) -> None:
        # (F5) Called on every row read: one item of the body that has a decision refuses the whole body.
        current_items: list[Mapping[str, Any]] = current["items"]
        if any(current_items[position[entry.item_id]].get("decision") for entry in body.items):
            raise already_decided()

    # One UpdateItem for every decision: either all of them are written or none (the request was reopened meanwhile).
    sets = ["updated_at = :now"]
    values: dict[str, Any] = {":now": decided_at, ":null": "NULL"}
    conditions: list[str] = []
    for number, entry in enumerate(body.items):
        index = position[entry.item_id]
        sets.append(f"#it[{index}].#d = :d{number}")
        conditions.append(f"#it[{index}].item_id = :iid{number}")
        # (F5) Decided once. A row made by the submit holds `decision: NULL`, so a NULL counts as no decision.
        conditions.append(f"(attribute_not_exists(#it[{index}].#d) OR attribute_type(#it[{index}].#d, :null))")
        values[f":d{number}"] = {"decision": entry.decision.value, "note": entry.note, "decided_at": decided_at}
        values[f":iid{number}"] = entry.item_id
    # (C2h) A line decided `request_more_evidence` is opened for the buyer in the same write.
    wanted = [entry.item_id for entry in body.items if entry.decision == SellerDecision.request_more_evidence]
    if awaiting:
        row, opened, email = _decide_while_awaiting(
            shop_id, request_id, row, sets, values, conditions, wanted, plan_email, ensure_undecided
        )
        stored_items = row["items"]
    else:
        opened, email = _write_decisions(
            shop_id, request_id, row, sets, values, conditions, wanted, plan_email, ensure_undecided
        )
    for entry in body.items:
        index = position[entry.item_id]
        name = stored_items[index]["product_name"]
        text = f"Người bán chọn {_DECISION_VI[entry.decision.value]} cho {name}."
        if entry.item_id in opened:
            text += f" {_OPENED_VI}"
        audit.record_best_effort(shop_id, request_id, LogActor.seller, LogAction.decision_recorded, text)
    # (E2) Only now, with the decision saved: send the email. It never changes the answer of this endpoint.
    mailer.deliver(
        shop_id=shop_id,
        request_id=request_id,
        buyer_email=str(row["buyer_email"]),
        record=email.record,
        shop_name=profile.shop_name,
        reply_to=profile.email,
        request_started_at=started_at,
    )
    return _detail_of(shop_id, _load(shop_id, request_id))


def _decide_while_awaiting(
    shop_id: str,
    request_id: str,
    row: dict[str, Any],
    sets: list[str],
    values: dict[str, Any],
    conditions: list[str],
    wanted: Sequence[str],
    plan_email: Callable[[Mapping[str, Any]], _EmailWrite],
    ensure_undecided: Callable[[Mapping[str, Any]], None],
) -> tuple[dict[str, Any], set[str], _EmailWrite]:
    """(P1) A decision on a request that is `awaiting_extra` ends the extra beat phase as way (c) of data.md: the
    decisions, the request going to `ready` (the first round's verdicts stay), the lines `pending` becoming
    `cancelled` and the session becoming `complete` are one `TransactWriteItems`, conditional on the status and on the
    session's `rev`. Returns the row the decision was written against, the lines opened for the buyer (C2h: the
    lines of `wanted` whose lock was still this request's; their `REMOVE` is in the same transaction) and the email
    record that was written with it (E2: also in that transaction, conditional on `decision_rounds`).

    Losing the race to the buyer's last extra beat, or to the clock, is read again: the request is then `assessing`
    (`409 invalid_state`: the web asks again when it is `ready`) or already `ready` (the decision is a plain one).
    """
    for _ in range(_DECIDE_ROUNDS):
        if row["status"] != RequestStatus.awaiting_extra.value:
            break
        ensure_undecided(row)  # (F5) also after a lost write: the row was read again
        session_row = db.get_item("capture_sessions", {"request_id": request_id})
        if session_row is not None and session_row.get("status") != extra_beat.EXTRA_PENDING:
            session_row = None  # not in the phase any more: the request alone is closed
        plan = extra_beat.plan_end(session_row, row, extra_beat.CANCELLED, final_status=RequestStatus.ready.value)
        email = plan_email(row)
        items: list[dict[str, Any]] = [] if plan.session_item is None else [plan.session_item]
        items.append(
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": {"shop_id": shop_id, "request_id": request_id},
                    "UpdateExpression": "SET " + ", ".join([*sets, *email.sets, "#s = :xready", *plan.item_sets]),
                    "ConditionExpression": " AND ".join(["#s = :xawaiting", *conditions, *email.conditions]),
                    "ExpressionAttributeNames": {
                        "#d": "decision",
                        "#s": "status",
                        "#it": "items",
                        **plan.names,
                        **email.names,
                    },
                    "ExpressionAttributeValues": {
                        **values,
                        **plan.values,
                        **email.values,
                        ":xready": RequestStatus.ready.value,
                        ":xawaiting": RequestStatus.awaiting_extra.value,
                    },
                }
            }
        )
        opened = _still_locked(shop_id, request_id, row["order_code"], wanted)
        unlock = _unlock_update(shop_id, request_id, row["order_code"], opened)
        if unlock is not None:
            items.append(unlock)
        try:
            db.dynamodb_client().transact_write_items(TransactItems=items)  # type: ignore[arg-type]
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                raise
            row = _load(shop_id, request_id)
            continue
        extra_beat.after_end(plan)
        return row, set(opened), email
    if row["status"] in _DECIDABLE:  # the phase ended meanwhile and the request is `ready` again: a plain decision
        opened_plain, email = _write_decisions(
            shop_id, request_id, row, sets, values, conditions, wanted, plan_email, ensure_undecided
        )
        return row, opened_plain, email
    raise invalid_state("Yêu cầu này vừa thay đổi trạng thái. Bạn tải lại trang rồi thử lại.")


def _still_locked(shop_id: str, request_id: str, order_code: str, item_ids: Sequence[str]) -> list[str]:
    """(C2h) The lines of `item_ids` whose lock on the order still points at this request, in the order given. A line
    whose lock was freed before, or taken by a newer request, is left out: it is not unlocked and it is no error."""
    if not item_ids:
        return []
    order = db.get_item("orders", {"shop_id": shop_id, "order_code": order_code}, attributes=["active_requests"])
    locks: Mapping[str, Any] = (order or {}).get("active_requests") or {}
    return [item_id for item_id in item_ids if locks.get(item_id) == request_id]


def _unlock_update(shop_id: str, request_id: str, order_code: str, item_ids: Sequence[str]) -> dict[str, Any] | None:
    """(C2h) One `Update` of the `orders` item: `REMOVE active_requests.<item_id>` for every line, each only while it
    still points at `request_id`. One operation for all lines (a transaction cannot hold two on one item). None when
    there is no line."""
    if not item_ids:
        return None
    names = {f"#i{number}": item_id for number, item_id in enumerate(item_ids)}
    return {
        "Update": {
            "TableName": db.table_name("orders"),
            "Key": {"shop_id": shop_id, "order_code": order_code},
            "UpdateExpression": "REMOVE " + ", ".join(f"active_requests.{name}" for name in names),
            "ConditionExpression": " AND ".join(f"active_requests.{name} = :rid" for name in names),
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": {":rid": request_id},
        }
    }


def _write_decisions(
    shop_id: str,
    request_id: str,
    row: dict[str, Any],
    sets: list[str],
    values: dict[str, Any],
    conditions: list[str],
    wanted: Sequence[str],
    plan_email: Callable[[Mapping[str, Any]], _EmailWrite],
    ensure_undecided: Callable[[Mapping[str, Any]], None],
) -> tuple[set[str], _EmailWrite]:
    """The decisions of a `ready` or `needs_human` request, conditional on the status and on each position still
    holding its `item_id`. Returns the lines opened for the buyer (C2h) and the email record written with them (E2).

    With no line to open it is one UpdateItem. Otherwise it is one `TransactWriteItems` with the decisions and the
    `REMOVE active_requests.<item_id>` of the lines of `wanted` that this request still locks. A lock that changed
    meanwhile cancels the transaction; the order is then read again and the line is left alone if it is no longer ours.

    (E2) The email record is composed from the row as read and added in the same write, conditional on
    `decision_rounds` still holding the value read. A write that loses any condition reads the row again and, while
    the request can still be decided, composes the email again with the new `round`: up to `_DECIDE_ROUNDS` times,
    then `409 invalid_state`.
    """
    for _ in range(_DECIDE_ROUNDS):
        ensure_undecided(row)  # (F5) also after a lost write: the row was read again
        opened = _still_locked(shop_id, request_id, row["order_code"], wanted)
        unlock = _unlock_update(shop_id, request_id, row["order_code"], opened)
        email = plan_email(row)
        names = {"#d": "decision", "#s": "status", "#it": "items", **email.names}
        expression_values = {**values, **email.values, ":ready": _DECIDABLE[0], ":human": _DECIDABLE[1]}
        condition = " AND ".join(["#s IN (:ready, :human)", *conditions, *email.conditions])
        update_expression = "SET " + ", ".join([*sets, *email.sets])
        try:
            if unlock is None:
                db.table("requests").update_item(
                    Key={"shop_id": shop_id, "request_id": request_id},
                    UpdateExpression=update_expression,
                    ConditionExpression=condition,
                    ExpressionAttributeNames=names,
                    ExpressionAttributeValues=expression_values,
                )
            else:
                transaction: list[dict[str, Any]] = [
                    {
                        "Update": {
                            "TableName": db.table_name("requests"),
                            "Key": {"shop_id": shop_id, "request_id": request_id},
                            "UpdateExpression": update_expression,
                            "ConditionExpression": condition,
                            "ExpressionAttributeNames": names,
                            "ExpressionAttributeValues": expression_values,
                        }
                    },
                    unlock,
                ]
                client: Any = db.dynamodb_client()
                client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code not in ("ConditionalCheckFailedException", "TransactionCanceledException"):
                raise
            row = _load(shop_id, request_id)
            if row["status"] not in _DECIDABLE:
                raise invalid_state("Yêu cầu này vừa thay đổi trạng thái. Bạn tải lại trang rồi thử lại.") from None
            continue
        return set(opened), email
    raise invalid_state("Yêu cầu này vừa thay đổi trạng thái. Bạn tải lại trang rồi thử lại.")


# ------------------------------------------------------------------------------------------ reopen (16)


def reopen(shop_id: str, request_id: str) -> RequestDetail:
    """Endpoint 16: one `TransactWriteItems`.

    1. Update the request to `reopened`, unless it already is.
    2. Update the order: `REMOVE active_requests.<item_id>` for the items of the request whose lock still points at
       this `request_id` (read first; C2h). An item that a decision of `request_more_evidence` opened, and a newer
       request took, keeps that lock. No lock left to free: the request alone becomes `reopened`.

    A condition that fails (the lock or the status changed) is read again, up to `_DECIDE_ROUNDS` times; a request that
    is `reopened` meanwhile answers `409 invalid_state`.

    (P1) A request that is `awaiting_extra` also ends the extra beat phase in the same transaction (way (c) of
    data.md): its `pending` lines become `cancelled` and the session `complete`.
    """
    if not ids.is_ulid(request_id):
        raise request_not_found()
    row = _load(shop_id, request_id)
    for _ in range(_DECIDE_ROUNDS):
        if row["status"] == RequestStatus.reopened.value:
            raise invalid_state("Yêu cầu này đã được mở lại.")
        item_ids = [item["item_id"] for item in row["items"]]
        # (C2h) Only the lines this request still locks are freed: one may have been opened by a decision of
        # `request_more_evidence` and taken by a newer request. A lock of another request is never touched.
        freed = _still_locked(shop_id, request_id, row["order_code"], item_ids)
        unlock = _unlock_update(shop_id, request_id, row["order_code"], freed)
        now = clock.iso_utc(clock.now())
        request_sets = ["#s = :reopened", "updated_at = :now"]
        request_names = {"#s": "status"}
        request_values: dict[str, Any] = {":reopened": RequestStatus.reopened.value, ":now": now}
        request_condition = "attribute_exists(request_id) AND #s <> :reopened"
        plan: extra_beat.EndPlan | None = None
        transaction: list[dict[str, Any]] = []
        if row["status"] == RequestStatus.awaiting_extra.value:
            # (P1) Way (c) of data.md: the extra beat phase ends in this very transaction.
            session_row = db.get_item("capture_sessions", {"request_id": request_id})
            if session_row is not None and session_row.get("status") != extra_beat.EXTRA_PENDING:
                session_row = None
            plan = extra_beat.plan_end(
                session_row, row, extra_beat.CANCELLED, final_status=RequestStatus.reopened.value
            )
            request_sets += plan.item_sets
            request_names |= plan.names
            request_values |= plan.values
            request_condition = "#s = :xawaiting"
            request_values[":xawaiting"] = RequestStatus.awaiting_extra.value
            if plan.session_item is not None:
                transaction.append(plan.session_item)
        transaction += [
            {
                "Update": {
                    "TableName": db.table_name("requests"),
                    "Key": {"shop_id": shop_id, "request_id": request_id},
                    "UpdateExpression": "SET " + ", ".join(request_sets),
                    "ConditionExpression": request_condition,
                    "ExpressionAttributeNames": request_names,
                    "ExpressionAttributeValues": request_values,
                }
            },
        ]
        if unlock is not None:
            transaction.append(unlock)
        client: Any = db.dynamodb_client()
        try:
            client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                raise
            # The status or a lock changed under us (a decision opened a line, a new request took one, the phase
            # ended): read again. A request that is `reopened` by now ends the loop with 409 at the top.
            row = _load(shop_id, request_id)
            continue
        if plan is not None:
            extra_beat.after_end(plan)
        audit.record(
            shop_id,
            request_id,
            LogActor.seller,
            LogAction.request_reopened,
            f"Người bán mở lại yêu cầu cho {len(freed)} sản phẩm của đơn {row['order_code']}.",
        )
        return _detail_of(shop_id, _load(shop_id, request_id))
    raise invalid_state("Yêu cầu này vừa thay đổi trạng thái. Bạn tải lại trang rồi thử lại.")
