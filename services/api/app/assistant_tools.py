"""The read-only tools of the seller's assistant (docs/contracts/api.md endpoint 32, ai.md section 6b).

Three tools, `list_requests`, `get_request` and `get_stats`. Each one is built with the `shop_id` of the seller's cookie
and reads under it only: no tool argument is a shop id, so the model cannot choose a shop. A request of another shop is
read as "not found", the same answer as a request that does not exist. Nothing here writes to DynamoDB, and a tool
result is put together field by field from the `AssistantToolResult` schema, never copied from a stored row, so the
name and the email of the buyer, `client_ip_hash`, images and S3 keys cannot get into it.

The three free text fields of a result (`complaint_text`, `decision.note`, `signals[].explanation_vi`) pass through
`mask_personal` first: an email or a phone number becomes `[đã ẩn]` (api.md "Che dữ liệu cá nhân").

`list_requests` reads like the inbox (endpoint 13) and shares its filter and label code, but it does not settle an
extra-beat phase that ran out of time: that is a write, and a tool never writes. A request that is a moment past
`extra_deadline_at` is therefore still shown as `awaiting_extra` until the seller's inbox or the buyer settles it.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app import clock, db, ids, inbox, orders
from app.errors import HttpError
from app.schemas.generated import (
    AssistantDecision,
    AssistantDecisionCounts,
    AssistantGetRequestData,
    AssistantItemDetail,
    AssistantLabelCounts,
    AssistantListData,
    AssistantListItem,
    AssistantReplyStep,
    AssistantRequestDetail,
    AssistantRequestRow,
    AssistantSignal,
    AssistantStatsData,
    AssistantStatusCounts,
    AssistantTool,
    AssistantToolCall,
    AssistantToolErrorCode,
    AssistantToolResult,
    ExtraBeatView,
    HardRuleCode,
    RequestLabel,
    RequestStatus,
    SuggestedAction,
)

MASK = "[đã ẩn]"
MAX_LISTED = 20  # `list_requests` returns at most this many requests
DEFAULT_STATS_DAYS = 7
MIN_DAYS, MAX_DAYS = 1, 30
_MIN_PHONE_DIGITS = 9
_COMPLAINT_MAX, _NOTE_MAX, _EXPLANATION_MAX = 1000, 1000, 300  # maxLength of the three free text fields

# What a tool needs of a `requests` row: nothing about the buyer, no frames, no capture.
_ROW_FIELDS = ("request_id", "created_at", "order_code", "status", "items", "extra_deadline_at")

_PHONE = re.compile(r"[+(]*\d[\d\s.\-()]*")
_WHITESPACE = re.compile(r"(\s+)")

_LABEL_VI: dict[str, str] = {
    "trusted": "Đáng tin",
    "need_more_evidence": "Cần thêm bằng chứng",
    "suspected_fake": "Nghi giả",
    "not_photo_verified": "Chưa xác thực bằng ảnh",
}
_STATUS_VI: dict[str, str] = {
    "capturing": "đang chụp",
    "assessing": "đang thẩm định",
    "awaiting_extra": "chờ chụp thêm",
    "ready": "đã có kết luận",
    "needs_human": "cần người xem",
    "capture_expired": "hết hạn chụp",
    "reopened": "đã mở lại",
}
_BAD_ARGUMENTS_VI = "Bỏ qua một lời gọi có tham số chưa hợp lệ"


# ------------------------------------------------------------------------------------------ personal data


def _looks_like_email(token: str) -> bool:
    """`\\S+@\\S+\\.\\S+` for a token without whitespace, in linear time (the pattern itself backtracks badly on a
    long string of `@`, and the text is typed by a stranger)."""
    at = token.find("@", 1)
    return at != -1 and token.find(".", at + 2, len(token) - 1) != -1


def _mask_phone(found: re.Match[str]) -> str:
    span = found.group()
    if sum(char.isdigit() for char in span) < _MIN_PHONE_DIGITS:
        return span
    core = span.rstrip(" \t\r\n.-(")
    return MASK + span[len(core) :]


def mask_personal(text: str, max_length: int) -> str:
    """`text` with every email and every phone number (9 digits or more, which may hold spaces, `.`, `-`, `(`, `)` and
    start with `+`) replaced by `[đã ẩn]`, then cut to `max_length`. Over-masking, for example a run of 9 digits that is
    not a phone number, is accepted."""
    parts = _WHITESPACE.split(text)
    masked = "".join(MASK if index % 2 == 0 and _looks_like_email(part) else part for index, part in enumerate(parts))
    return _PHONE.sub(_mask_phone, masked)[:max_length]


# ----------------------------------------------------------------------------------------------- results


@dataclass(frozen=True, slots=True)
class ToolRun:
    """What one tool call gives: the result for the model, the step the web shows, the request ids the result holds
    (the only ids the answer may cite)."""

    result: AssistantToolResult
    step: AssistantReplyStep
    request_ids: tuple[str, ...] = ()


def _bad_arguments(call: AssistantToolCall) -> ToolRun:
    result = AssistantToolResult(tool=call.tool, ok=False, error_code=AssistantToolErrorCode.bad_arguments, data=None)
    return ToolRun(result, AssistantReplyStep(tool=call.tool, request_id=None, summary_vi=_BAD_ARGUMENTS_VI))


def _label(value: str | None) -> RequestLabel | None:
    return None if value is None else RequestLabel(value)


def _days_ok(days: int | None) -> bool:
    return days is None or MIN_DAYS <= days <= MAX_DAYS


def _since(days: int) -> str:
    return clock.iso_utc(clock.now() - timedelta(days=days))


class Tools:
    """The three tools of one question of one shop. `run` never raises for a wrong argument: it answers `ok: false`,
    `bad_arguments`, so the model sees the mistake and can correct it in the next round."""

    def __init__(self, shop_id: str) -> None:
        self._shop_id = shop_id

    def run(self, call: AssistantToolCall) -> ToolRun:
        if call.tool is AssistantTool.list_requests:
            return self._list_requests(call)
        if call.tool is AssistantTool.get_request:
            return self._get_request(call)
        return self._get_stats(call)

    # ---- list_requests
    def _list_requests(self, call: AssistantToolCall) -> ToolRun:
        label = None if call.label is None else call.label.value
        status = None if call.status is None else call.status.value
        code = orders.normalize_code(call.order_code) if call.order_code else None
        if not _days_ok(call.days):
            return _bad_arguments(call)
        try:
            inbox._validated_filters(label, status)
        except HttpError:
            return _bad_arguments(call)
        rows = db.query_by_shop("requests", self._shop_id, attributes=_ROW_FIELDS, newest_first=True)
        if code is not None:
            rows = [row for row in rows if row.get("order_code") == code]
        if call.days is not None:
            since = _since(call.days)
            rows = [row for row in rows if str(row["created_at"]) >= since]
        matching = [row for row in rows if inbox._matches(row, label, status, of_order=code is not None)][
            : inbox.MAX_LISTED_REQUESTS
        ]
        listed = [_row_of(row) for row in matching[:MAX_LISTED]]
        data = AssistantListData(requests=listed, total_matching=len(matching))
        result = AssistantToolResult(tool=call.tool, ok=True, error_code=None, data=data)
        summary = f"Xem {len(matching)} yêu cầu"
        if label is not None:
            summary += f" nhãn {_LABEL_VI[label]}"
        if status is not None:
            summary += f" {_STATUS_VI[status]}"
        if code is not None:
            summary += f" của đơn {code}"
        if call.days is not None:
            summary += f" trong {call.days} ngày qua"
        step = AssistantReplyStep(tool=call.tool, request_id=None, summary_vi=summary)
        return ToolRun(result, step, tuple(row.request_id for row in listed))

    # ---- get_request
    def _get_request(self, call: AssistantToolCall) -> ToolRun:
        request_id = call.request_id
        if request_id is None or not ids.is_ulid(request_id):
            return _bad_arguments(call)
        row = db.get_item("requests", {"shop_id": self._shop_id, "request_id": request_id}, attributes=_ROW_FIELDS)
        if row is None:  # also a request of another shop: the key holds this shop's id, so it is not found
            data = AssistantGetRequestData(found=False, request=None)
            result = AssistantToolResult(tool=call.tool, ok=True, error_code=None, data=data)
            step = AssistantReplyStep(tool=call.tool, request_id=None, summary_vi="Mở một yêu cầu: không tìm thấy")
            return ToolRun(result, step)
        data = AssistantGetRequestData(found=True, request=_detail_of(row))
        result = AssistantToolResult(tool=call.tool, ok=True, error_code=None, data=data)
        step = AssistantReplyStep(tool=call.tool, request_id=request_id, summary_vi=f"Mở yêu cầu {request_id[:8]}…")
        return ToolRun(result, step, (request_id,))

    # ---- get_stats
    def _get_stats(self, call: AssistantToolCall) -> ToolRun:
        if not _days_ok(call.days):
            return _bad_arguments(call)
        days = DEFAULT_STATS_DAYS if call.days is None else call.days
        since = _since(days)
        rows = [
            row
            for row in db.query_by_shop("requests", self._shop_id, attributes=_ROW_FIELDS, newest_first=True)
            if str(row["created_at"]) >= since
        ]
        by_label: Counter[str] = Counter()
        by_status: Counter[str] = Counter()
        by_decision: Counter[str] = Counter()
        for row in rows:
            label, _ = inbox.request_label_and_score(row["items"])
            by_label[label or "unlabeled"] += 1
            by_status[str(row["status"])] += 1
            for item in row["items"]:
                if item.get("decision"):
                    by_decision[str(item["decision"]["decision"])] += 1
        data = AssistantStatsData(
            days=days,
            total_requests=len(rows),
            by_label=AssistantLabelCounts(
                trusted=by_label["trusted"],
                need_more_evidence=by_label["need_more_evidence"],
                suspected_fake=by_label["suspected_fake"],
                not_photo_verified=by_label["not_photo_verified"],
                unlabeled=by_label["unlabeled"],
            ),
            by_status=AssistantStatusCounts(**{entry.value: by_status[entry.value] for entry in RequestStatus}),
            items_by_decision=AssistantDecisionCounts(
                refund=by_decision["refund"],
                reject=by_decision["reject"],
                request_more_evidence=by_decision["request_more_evidence"],
            ),
        )
        result = AssistantToolResult(tool=call.tool, ok=True, error_code=None, data=data)
        step = AssistantReplyStep(tool=call.tool, request_id=None, summary_vi=f"Xem thống kê {days} ngày")
        return ToolRun(result, step)


# ------------------------------------------------------------------------------- rows to tool data


def _row_of(row: Mapping[str, Any]) -> AssistantRequestRow:
    items: Sequence[Mapping[str, Any]] = row["items"]
    label, score = inbox.request_label_and_score(items)
    return AssistantRequestRow(
        request_id=row["request_id"],
        created_at=row["created_at"],
        order_code=row["order_code"],
        status=row["status"],
        label=_label(label),
        trust_score=score,
        items=[
            AssistantListItem(
                item_id=item["item_id"],
                product_name=item["product_name"],
                quantity=inbox.item_quantity(item),
                group=item["classification"]["group"],
                label=_label(inbox.item_label(item)),
                trust_score=inbox.item_score(item),
                decision=inbox._decision_value(item),
            )
            for item in items
        ],
    )


def _detail_of(row: Mapping[str, Any]) -> AssistantRequestDetail:
    awaiting = row["status"] == RequestStatus.awaiting_extra.value
    label, score = inbox.request_label_and_score(row["items"])
    return AssistantRequestDetail(
        request_id=row["request_id"],
        created_at=row["created_at"],
        order_code=row["order_code"],
        status=row["status"],
        label=_label(label),
        trust_score=score,
        extra_deadline_at=row.get("extra_deadline_at") if awaiting else None,
        items=[_item_detail(item) for item in row["items"]],
    )


def _item_detail(item: Mapping[str, Any]) -> AssistantItemDetail:
    verdict: Mapping[str, Any] = item.get("verdict") or {}
    decision = item.get("decision")
    action = verdict.get("suggested_action")
    return AssistantItemDetail(
        item_id=item["item_id"],
        product_name=item["product_name"],
        quantity=inbox.item_quantity(item),
        line_value_vnd=inbox.item_line_value(item),
        complaint_text=mask_personal(str(item["complaint_text"]), _COMPLAINT_MAX) or MASK,
        group=item["classification"]["group"],
        product_mismatch=bool(item["classification"].get("product_mismatch")),
        label=_label(inbox.item_label(item)),
        trust_score=inbox.item_score(item),
        suggested_action=None if action is None else SuggestedAction(action),
        signals=[
            AssistantSignal(
                key=signal["key"],
                status=signal["status"],
                explanation_vi=mask_personal(str(signal["explanation_vi"]), _EXPLANATION_MAX) or MASK,
            )
            for signal in verdict.get("signals", [])
        ],
        hard_rules=[
            HardRuleCode(rule["code"] if isinstance(rule, Mapping) else rule) for rule in verdict.get("hard_rules", [])
        ],
        extra_beat=ExtraBeatView.model_validate(item["extra"]) if item.get("extra") else None,
        decision=None
        if not decision
        else AssistantDecision(
            decision=decision["decision"],
            note=None if decision.get("note") is None else mask_personal(str(decision["note"]), _NOTE_MAX),
        ),
    )
