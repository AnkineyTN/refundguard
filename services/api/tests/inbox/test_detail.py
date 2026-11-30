"""Endpoint 14: the conclusion page (api.md section 5)."""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.inbox.conftest import (
    BUYER_EMAIL,
    BUYER_NAME,
    Line,
    build_request,
    get_detail,
    put_audit,
)
from tests.seller_helpers import Seller, call

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

MISSING = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"


def test_the_page_matches_request_detail_and_has_a_verdict_per_item(seller: Seller) -> None:
    built = build_request(
        seller,
        lines=[
            Line(label="trusted", score=93, verdict=True),
            Line(label="need_more_evidence", score=64, verdict=True),
            Line(group="not_verifiable"),
        ],
    )
    detail = get_detail(seller, built.request_id)
    assert_matches_schema("request_detail", detail)
    items = detail["items"]
    assert [item["item_id"] for item in items] == ["i1", "i2", "i3"]
    assert [(item["verdict"] or {}).get("label") for item in items] == ["trusted", "need_more_evidence", None]
    assert [item["verdict"]["item_id"] for item in items[:2]] == ["i1", "i2"]
    assert [item["label"] for item in items] == ["trusted", "need_more_evidence", "not_photo_verified"]
    assert [item["trust_score"] for item in items] == [93, 64, None]
    assert (detail["label"], detail["trust_score"]) == ("need_more_evidence", 64)
    assert [item["price_vnd"] for item in items] == [100_000, 200_000, 300_000]
    assert all(item["product_id"] and item["product_name"] for item in items)
    assert detail["order"] == {"order_code": built.order_code, "order_value_vnd": 600_000}
    assert detail["buyer"] == {"full_name": BUYER_NAME, "email": BUYER_EMAIL}
    assert detail["classification_source"] == "model"


def test_an_item_that_is_not_assessed_yet_has_a_null_verdict(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(), Line(label="trusted", score=90, verdict=True)], status="assessing")
    detail = get_detail(seller, built.request_id)
    assert detail["items"][0]["verdict"] is None
    assert detail["items"][0]["evidence_images"] == []
    assert detail["items"][1]["verdict"] is not None
    assert (detail["label"], detail["trust_score"]) == (None, None)


def test_image_urls_are_presigned_gets_of_fifteen_minutes_made_fresh_each_time(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    first = get_detail(seller, built.request_id)
    urls: list[str] = [image["url"] for image in first["items"][0]["evidence_images"]]
    urls += [image["url"] for image in first["items"][0]["reference_images"]]
    urls += [frame["url"] for beat in first["capture"] for attempt in beat["attempts"] for frame in attempt["frames"]]
    assert len(first["items"][0]["evidence_images"]) == 3
    assert len(first["items"][0]["reference_images"]) == 1
    assert len(urls) == 3 + 1 + 4
    for url in urls:
        assert re.search(r"X-Amz-Expires=900(&|$)", url), url
        assert "X-Amz-Signature=" in url
    keys_of_evidence = {image["slot"]: image["url"] for image in first["items"][0]["evidence_images"]}
    assert f"frames/{built.shop_id}/{built.request_id}/b1-a1-f1.jpg" in keys_of_evidence["overview"]
    assert f"references/{built.shop_id}/" in keys_of_evidence["reference_1"]
    assert f"references/{built.shop_id}/" in first["items"][0]["reference_images"][0]["url"]
    assert [image["slot"] for image in first["items"][0]["evidence_images"]] == ["overview", "closeup", "reference_1"]


def test_every_call_signs_again(seller: Seller, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import media

    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    real = media.presign_get
    signed: list[str] = []

    def spy(key: str, *args: Any, **kwargs: Any) -> str:
        signed.append(key)
        return real(key, *args, **kwargs)

    monkeypatch.setattr("app.inbox.media.presign_get", spy)
    first = get_detail(seller, built.request_id)
    per_call = len(signed)
    assert per_call == 3 + 1 + 4  # evidence, reference and capture frames
    assert len(first["items"][0]["evidence_images"]) == 3
    second = get_detail(seller, built.request_id)
    assert len(signed) == 2 * per_call
    assert signed[per_call:] == signed[:per_call]
    assert len(second["items"][0]["evidence_images"]) == 3


def test_deleted_frames_have_no_urls_but_reference_images_stay(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)], frames_deleted=True)
    detail = get_detail(seller, built.request_id)
    assert_matches_schema("request_detail", detail)
    assert detail["frames_deleted"] is True
    assert [image["slot"] for image in detail["items"][0]["evidence_images"]] == ["reference_1"]
    assert all(attempt["frames"] == [] for beat in detail["capture"] for attempt in beat["attempts"])


def test_a_foreign_key_in_a_verdict_is_never_signed(seller: Seller, other_seller: Seller) -> None:
    from app import db

    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET #it[0].verdict.evidence_images[0].s3_key = :k",
        ExpressionAttributeNames={"#it": "items"},
        ExpressionAttributeValues={":k": f"references/{other_seller.shop_id}/01KB2X8M1C3D5F7H9J2K4M6N8P.jpg"},
    )
    slots = [image["slot"] for image in get_detail(seller, built.request_id)["items"][0]["evidence_images"]]
    assert slots == ["closeup", "reference_1"]


def test_the_log_is_the_audit_trail_oldest_first(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    put_audit(built.request_id, built.shop_id, "2026-11-29T08:43:33.000Z", "assessment_ready")
    put_audit(built.request_id, built.shop_id, "2026-11-29T08:40:00.000Z", "request_created", actor="buyer")
    detail = get_detail(seller, built.request_id)
    assert [(entry["action"], entry["actor"]) for entry in detail["log"]] == [
        ("request_created", "buyer"),
        ("assessment_ready", "system"),
    ]


def test_the_log_of_another_request_is_not_mixed_in(seller: Seller) -> None:
    mine = build_request(seller)
    other = build_request(seller)
    put_audit(other.request_id, other.shop_id, "2026-11-29T08:40:00.000Z", "request_created", actor="buyer")
    assert get_detail(seller, mine.request_id)["log"] == []


def test_an_unknown_request_is_404(seller: Seller) -> None:
    response = call("GET", f"/api/seller/requests/{MISSING}", cookie=seller.cookie)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"


def test_a_malformed_request_id_is_404(seller: Seller) -> None:
    response = call("GET", "/api/seller/requests/not-a-ulid", cookie=seller.cookie)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"


def test_the_request_of_another_shop_is_404_like_one_that_does_not_exist(seller: Seller, other_seller: Seller) -> None:
    theirs = build_request(other_seller, lines=[Line(label="trusted", score=93, verdict=True)])
    foreign = call("GET", f"/api/seller/requests/{theirs.request_id}", cookie=seller.cookie)
    missing = call("GET", f"/api/seller/requests/{MISSING}", cookie=seller.cookie)
    assert foreign["statusCode"] == missing["statusCode"] == 404
    assert json_body(foreign) == json_body(missing)
    assert theirs.request_id not in foreign["body"]


def test_the_page_needs_a_session() -> None:
    response = call("GET", f"/api/seller/requests/{MISSING}")
    assert response["statusCode"] == 401


def test_a_group_c_item_is_not_photo_verified_whatever_the_row_says(seller: Seller) -> None:
    from app import db

    built = build_request(seller, lines=[Line(group="not_verifiable"), Line(label="trusted", score=90, verdict=True)])
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET #it[0].#l = :l, #it[0].trust_score = :t",
        ExpressionAttributeNames={"#it": "items", "#l": "label"},
        ExpressionAttributeValues={":l": "trusted", ":t": 5},
    )
    detail = get_detail(seller, built.request_id)
    assert (detail["items"][0]["label"], detail["items"][0]["trust_score"]) == ("not_photo_verified", None)
    assert (detail["label"], detail["trust_score"]) == ("not_photo_verified", 90)


def test_no_log_line_holds_a_name_an_email_or_a_complaint(seller: Seller, caplog: pytest.LogCaptureFixture) -> None:
    from tests.inbox.conftest import COMPLAINT

    caplog.set_level(0)
    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True)])
    base = f"/api/seller/requests/{built.request_id}"
    body = {"items": [{"item_id": "i1", "decision": "refund", "note": None}]}
    call("GET", "/api/seller/requests", cookie=seller.cookie)
    call("GET", base, cookie=seller.cookie)
    call("POST", f"{base}/decision", body=body, cookie=seller.cookie)
    call("POST", f"{base}/reopen", cookie=seller.cookie)
    call("POST", f"{base}/reopen", cookie=seller.cookie)
    # Only our own loggers: botocore and moto log request and response bodies at DEBUG, which Lambda does not enable.
    ours = [r.getMessage() for r in caplog.records if not r.name.startswith(("boto", "urllib3", "moto", "s3transfer"))]
    for secret in (BUYER_NAME, BUYER_EMAIL, COMPLAINT):
        assert not any(secret in message for message in ours)
