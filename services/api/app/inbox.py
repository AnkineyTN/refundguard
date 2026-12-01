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

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app import audit, clock, db, ids, media, orders, products
from app.errors import HttpError, validation_failed
from app.schemas.generated import (
    ApiErrorCode,
    ApiFieldError,
    BuyerContact,
    CaptureBeatView,
    ClassificationSource,
    DecisionRequest,
    DecisionView,
    EvidenceImageView,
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
    return row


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
        verdict = Verdict.model_validate(item["verdict"]) if item.get("verdict") else None
        decision = item.get("decision")
        items.append(
            RequestItemView(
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
            )
        )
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
    )


def detail(shop_id: str, request_id: str) -> RequestDetail:
    """Endpoint 14. A malformed id cannot exist, so DynamoDB is not asked."""
    if not ids.is_ulid(request_id):
        raise request_not_found()
    return _detail_of(shop_id, _load(shop_id, request_id))


# --------------------------------------------------------------------------------------------- audit


def _conditional_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


# ----------------------------------------------------------------------------------------- decide (15)


def decide(shop_id: str, request_id: str, body: DecisionRequest) -> RequestDetail:
    """Endpoint 15: record the seller's decision for each item in the body.

    `400 validation_failed` for an `item_id` that repeats or is not in the request; `409 invalid_state` unless the
    request is `ready` or `needs_human`. All decisions are one `SET items[n].decision, ...` in a single UpdateItem,
    conditional on the status and on each position still holding its `item_id`: they are written together or not at
    all, items left out of the body keep their decision, and a request that was reopened a moment ago is not changed.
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
            problems.append(ApiFieldError(field=f"items.{number}.item_id", message_vi="Món này bị lặp lại."))
        elif entry.item_id not in position:
            problems.append(ApiFieldError(field=f"items.{number}.item_id", message_vi="Món này không thuộc yêu cầu."))
        seen.add(entry.item_id)
    if problems:
        raise validation_failed(problems)
    if row["status"] not in _DECIDABLE:
        raise invalid_state("Yêu cầu này chưa có kết luận để quyết định. Bạn quay lại khi kết luận đã sẵn sàng.")

    decided_at = clock.iso_utc(clock.now())
    # One UpdateItem for every decision: either all of them are written or none (the request was reopened meanwhile).
    sets = ["updated_at = :now"]
    values: dict[str, Any] = {":now": decided_at, ":ready": _DECIDABLE[0], ":human": _DECIDABLE[1]}
    conditions = ["#s IN (:ready, :human)"]
    for number, entry in enumerate(body.items):
        index = position[entry.item_id]
        sets.append(f"#it[{index}].#d = :d{number}")
        conditions.append(f"#it[{index}].item_id = :iid{number}")
        values[f":d{number}"] = {"decision": entry.decision.value, "note": entry.note, "decided_at": decided_at}
        values[f":iid{number}"] = entry.item_id
    try:
        db.table("requests").update_item(
            Key={"shop_id": shop_id, "request_id": request_id},
            UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression=" AND ".join(conditions),
            ExpressionAttributeNames={"#d": "decision", "#s": "status", "#it": "items"},
            ExpressionAttributeValues=values,
        )
    except ClientError as error:
        if _conditional_failed(error):
            raise invalid_state("Yêu cầu này vừa thay đổi trạng thái. Bạn tải lại trang rồi thử lại.") from None
        raise
    for entry in body.items:
        index = position[entry.item_id]
        name = stored_items[index]["product_name"]
        audit.record(
            shop_id,
            request_id,
            LogActor.seller,
            LogAction.decision_recorded,
            f"Người bán chọn {_DECISION_VI[entry.decision.value]} cho {name}.",
        )
    return _detail_of(shop_id, _load(shop_id, request_id))


# ------------------------------------------------------------------------------------------ reopen (16)


def reopen(shop_id: str, request_id: str) -> RequestDetail:
    """Endpoint 16: one `TransactWriteItems`.

    1. Update the request to `reopened`, unless it already is.
    2. Update the order: `REMOVE active_requests.<item_id>` for every item of the request, each only while it still
       points at this `request_id`. Locks of other requests are not touched.

    Either condition failing cancels both and answers `409 invalid_state`.
    """
    if not ids.is_ulid(request_id):
        raise request_not_found()
    row = _load(shop_id, request_id)
    if row["status"] == RequestStatus.reopened.value:
        raise invalid_state("Yêu cầu này đã được mở lại.")
    item_ids = [item["item_id"] for item in row["items"]]
    names = {f"#i{number}": item_id for number, item_id in enumerate(item_ids)}
    condition = " AND ".join(f"active_requests.{name} = :rid" for name in names)
    now = clock.iso_utc(clock.now())
    client: Any = db.dynamodb_client()
    try:
        client.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": db.table_name("requests"),
                        "Key": {"shop_id": shop_id, "request_id": request_id},
                        "UpdateExpression": "SET #s = :reopened, updated_at = :now",
                        "ConditionExpression": "attribute_exists(request_id) AND #s <> :reopened",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":reopened": RequestStatus.reopened.value, ":now": now},
                    }
                },
                {
                    "Update": {
                        "TableName": db.table_name("orders"),
                        "Key": {"shop_id": shop_id, "order_code": row["order_code"]},
                        "UpdateExpression": "REMOVE " + ", ".join(f"active_requests.{name}" for name in names),
                        "ConditionExpression": condition,
                        "ExpressionAttributeNames": names,
                        "ExpressionAttributeValues": {":rid": request_id},
                    }
                },
            ]
        )
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
            raise invalid_state("Yêu cầu này đã được mở lại hoặc không còn giữ món nào của đơn.") from None
        raise
    audit.record(
        shop_id,
        request_id,
        LogActor.seller,
        LogAction.request_reopened,
        f"Người bán mở lại yêu cầu cho {len(item_ids)} món của đơn {row['order_code']}.",
    )
    return _detail_of(shop_id, _load(shop_id, request_id))
