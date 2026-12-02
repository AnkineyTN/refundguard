"""Endpoint 15: the seller's decision (api.md section 5)."""

from __future__ import annotations

from typing import Any

import pytest

from app import db
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.inbox.conftest import Built, Line, build_request, get_detail, request_row
from tests.seller_helpers import Seller, call

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

MISSING = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"


def decide(seller: Seller, request_id: str, items: Any) -> dict[str, Any]:
    return call("POST", f"/api/seller/requests/{request_id}/decision", body={"items": items}, cookie=seller.cookie)


def entry(item_id: str, decision: str = "refund", note: str | None = None) -> dict[str, Any]:
    return {"item_id": item_id, "decision": decision, "note": note}


def three_items(seller: Seller, status: str = "ready") -> Built:
    return build_request(
        seller,
        lines=[
            Line(label="trusted", score=93, verdict=True),
            Line(label="need_more_evidence", score=64, verdict=True),
            Line(group="not_verifiable"),
        ],
        status=status,
    )


def audit_rows(request_id: str) -> list[dict[str, Any]]:
    from boto3.dynamodb.conditions import Key

    items = db.table("audit_log").query(KeyConditionExpression=Key("request_id").eq(request_id))["Items"]
    return [dict(item) for item in items]


def test_a_decision_is_saved_and_returned_in_the_page(seller: Seller) -> None:
    built = three_items(seller)
    response = decide(seller, built.request_id, [entry("i1", "refund", "Đồng ý hoàn.")])
    assert response["statusCode"] == 200, response["body"]
    detail = json_body(response)
    assert_matches_schema("request_detail", detail)
    assert detail["items"][0]["decision"]["decision"] == "refund"
    assert detail["items"][0]["decision"]["note"] == "Đồng ý hoàn."
    assert detail["items"][0]["decision"]["decided_at"].endswith("Z")
    assert get_detail(seller, built.request_id)["items"][0]["decision"]["decision"] == "refund"


def test_a_decision_for_one_item_leaves_the_decision_of_another_alone(seller: Seller) -> None:
    built = build_request(
        seller,
        lines=[Line(label="trusted", score=90, verdict=True, decision="reject"), Line(label="trusted", score=80)],
    )
    before = request_row(built.shop_id, built.request_id)["items"][0]["decision"]
    assert decide(seller, built.request_id, [entry("i2", "request_more_evidence")])["statusCode"] == 200
    items = request_row(built.shop_id, built.request_id)["items"]
    assert items[0]["decision"] == before
    assert items[1]["decision"]["decision"] == "request_more_evidence"


def test_several_items_in_one_body_and_a_later_body_changes_one_of_them(seller: Seller) -> None:
    built = three_items(seller)
    assert decide(seller, built.request_id, [entry("i1"), entry("i3", "reject")])["statusCode"] == 200
    assert (
        decide(seller, built.request_id, [entry("i1", "request_more_evidence", "Cần thêm ảnh.")])["statusCode"] == 200
    )
    items = get_detail(seller, built.request_id)["items"]
    assert [(item["decision"] or {}).get("decision") for item in items] == ["request_more_evidence", None, "reject"]


def test_needs_human_can_be_decided(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="suspected_fake", score=12, verdict=True)], status="needs_human")
    assert decide(seller, built.request_id, [entry("i1", "reject")])["statusCode"] == 200


@pytest.mark.parametrize("status", ["assessing", "awaiting_extra", "capturing", "reopened"])
def test_other_statuses_are_409_invalid_state_and_nothing_is_written(seller: Seller, status: str) -> None:
    built = three_items(seller, status=status)
    response = decide(seller, built.request_id, [entry("i1")])
    assert response["statusCode"] == 409
    assert error_code(response) == "invalid_state"
    assert all(item["decision"] is None for item in request_row(built.shop_id, built.request_id)["items"])
    assert audit_rows(built.request_id) == []


def test_f1_capture_expired_with_a_verdict_can_be_decided_and_keeps_its_status(seller: Seller) -> None:
    built = three_items(seller, status="capture_expired")
    response = decide(seller, built.request_id, [entry("i1"), entry("i2", "reject")])
    assert response["statusCode"] == 200, response["body"]
    assert_matches_schema("request_detail", json_body(response))
    row = request_row(built.shop_id, built.request_id)
    assert row["status"] == "capture_expired"
    decided = [item["decision"]["decision"] if item["decision"] else None for item in row["items"]]
    assert decided == ["refund", "reject", None]


def test_f1_capture_expired_without_any_verdict_is_409_and_nothing_is_written(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(), Line(group="not_verifiable")], status="capture_expired")
    response = decide(seller, built.request_id, [entry("i1")])
    assert response["statusCode"] == 409
    assert error_code(response) == "invalid_state"
    assert all(item["decision"] is None for item in request_row(built.shop_id, built.request_id)["items"])
    assert audit_rows(built.request_id) == []


def test_a_repeated_item_id_is_400(seller: Seller) -> None:
    built = three_items(seller)
    response = decide(seller, built.request_id, [entry("i1"), entry("i1", "reject")])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert json_body(response)["error"]["details"]["fields"][0]["field"] == "items.1.item_id"
    assert all(item["decision"] is None for item in request_row(built.shop_id, built.request_id)["items"])


def test_an_item_id_that_is_not_in_the_request_is_400(seller: Seller) -> None:
    built = three_items(seller)
    response = decide(seller, built.request_id, [entry("i1"), entry("i4")])
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert request_row(built.shop_id, built.request_id)["items"][0]["decision"] is None  # all or nothing


@pytest.mark.parametrize(
    "body",
    [
        {"items": []},
        {"items": [{"item_id": "i1", "decision": "maybe", "note": None}]},
        {"items": [{"item_id": "i1", "decision": "refund"}]},
        {"items": [{"item_id": "i11", "decision": "refund", "note": None}]},
        {},
    ],
)
def test_a_body_that_breaks_the_schema_is_400(seller: Seller, body: Any) -> None:
    built = three_items(seller)
    response = call("POST", f"/api/seller/requests/{built.request_id}/decision", body=body, cookie=seller.cookie)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"


def test_each_item_writes_one_decision_recorded_line_without_personal_data(seller: Seller) -> None:
    built = three_items(seller)
    decide(seller, built.request_id, [entry("i1", "refund", "Ghi chú riêng."), entry("i3", "reject")])
    rows = audit_rows(built.request_id)
    assert len(rows) == 2
    for row in rows:
        assert row["action"] == "decision_recorded"
        assert row["actor"] == "seller"
        assert row["shop_id"] == built.shop_id
        assert row["at_event"].startswith(row["at"] + "#")
        assert "Phạm" not in row["detail_vi"]
        assert "example.com" not in row["detail_vi"]
        assert "Ghi chú riêng" not in row["detail_vi"]
    assert {row["detail_vi"].split(" cho ")[0] for row in rows} == {
        "Người bán chọn Hoàn tiền",
        "Người bán chọn Từ chối",
    }
    log = get_detail(seller, built.request_id)["log"]
    assert [entry_["action"] for entry_ in log] == ["decision_recorded", "decision_recorded"]


def test_an_unknown_request_is_404(seller: Seller) -> None:
    response = decide(seller, MISSING, [entry("i1")])
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"


def test_a_shop_cannot_decide_on_the_request_of_another_shop(seller: Seller, other_seller: Seller) -> None:
    theirs = three_items(other_seller)
    response = decide(seller, theirs.request_id, [entry("i1")])
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"
    assert all(item["decision"] is None for item in request_row(theirs.shop_id, theirs.request_id)["items"])
    assert audit_rows(theirs.request_id) == []


def test_deciding_needs_a_session() -> None:
    response = call("POST", f"/api/seller/requests/{MISSING}/decision", body={"items": [entry("i1")]})
    assert response["statusCode"] == 401


def test_decisions_are_one_write_so_a_failed_condition_writes_none(
    seller: Seller, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import inbox

    built = three_items(seller)
    real_load = inbox._load

    def load_then_reopen(shop_id: str, request_id: str) -> dict[str, Any]:
        row = real_load(shop_id, request_id)
        # The request is reopened after it was read and before the decisions are written.
        db.table("requests").update_item(
            Key={"shop_id": shop_id, "request_id": request_id},
            UpdateExpression="SET #s = :s",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": "reopened"},
        )
        return row

    monkeypatch.setattr(inbox, "_load", load_then_reopen)
    response = decide(seller, built.request_id, [entry("i1"), entry("i2", "reject"), entry("i3")])
    assert response["statusCode"] == 409
    assert error_code(response) == "invalid_state"
    assert all(item["decision"] is None for item in request_row(built.shop_id, built.request_id)["items"])
    assert audit_rows(built.request_id) == []
