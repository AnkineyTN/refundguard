"""Endpoint 13: the inbox (api.md section 5)."""

from __future__ import annotations

from typing import Any

import pytest

from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.inbox.conftest import Built, Line, build_request
from tests.seller_helpers import Seller, call

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")


def inbox(seller: Seller, **query: str) -> dict[str, Any]:
    response = call("GET", "/api/seller/requests", cookie=seller.cookie, query=query or None)
    assert response["statusCode"] == 200, response["body"]
    body: dict[str, Any] = json_body(response)
    assert_matches_schema("request_list", body)
    return body


def ids_of(body: dict[str, Any]) -> list[str]:
    return [entry["request_id"] for entry in body["items"]]


# A damage item that was assessed, and one that is not assessed yet.
def done(label: str, score: int) -> Line:
    return Line(label=label, score=score, verdict=True)


def open_item() -> Line:
    return Line()


def test_the_ten_states_come_in_the_order_of_api_md(seller: Seller, fake_clock: FakeClock) -> None:
    """needs_human, the four labels, then assessing, awaiting_extra, capturing, capture_expired, reopened.
    The requests are made from the last to the first, so the order cannot come from creation time."""
    wanted: list[tuple[str, str, list[Line]]] = [
        ("needs_human", "needs_human", [done("suspected_fake", 20)]),
        ("suspected_fake", "ready", [done("suspected_fake", 20)]),
        ("need_more_evidence", "ready", [done("need_more_evidence", 60)]),
        ("not_photo_verified", "ready", [done("trusted", 95), Line(group="not_verifiable")]),
        ("trusted", "ready", [done("trusted", 95)]),
        ("assessing", "assessing", [open_item()]),
        ("awaiting_extra", "awaiting_extra", [open_item()]),
        ("capturing", "capturing", [open_item()]),
        ("capture_expired", "capture_expired", [open_item()]),
        ("reopened", "reopened", [open_item()]),
    ]
    built: dict[str, Built] = {}
    for name, status, lines in reversed(wanted):
        fake_clock.advance(1)
        built[name] = build_request(seller, lines=lines, status=status)
    body = inbox(seller)
    assert ids_of(body) == [built[name].request_id for name, _, _ in wanted]
    assert [(entry["status"], entry["label"]) for entry in body["items"]][:5] == [
        ("needs_human", "suspected_fake"),
        ("ready", "suspected_fake"),
        ("ready", "need_more_evidence"),
        ("ready", "not_photo_verified"),
        ("ready", "trusted"),
    ]


def test_a_lower_score_goes_first_then_the_newer_request(seller: Seller, fake_clock: FakeClock) -> None:
    old_low = build_request(seller, lines=[done("need_more_evidence", 40)])
    fake_clock.advance(1)
    old_high = build_request(seller, lines=[done("need_more_evidence", 70)])
    fake_clock.advance(1)
    new_low = build_request(seller, lines=[done("need_more_evidence", 40)])
    fake_clock.advance(1)
    new_high = build_request(seller, lines=[done("need_more_evidence", 70)])
    assert ids_of(inbox(seller)) == [
        new_low.request_id,
        old_low.request_id,
        new_high.request_id,
        old_high.request_id,
    ]


def test_the_label_of_a_request_is_the_worst_and_the_score_the_lowest(seller: Seller) -> None:
    built = build_request(
        seller, lines=[done("trusted", 95), done("need_more_evidence", 61), Line(group="not_verifiable")]
    )
    (entry,) = inbox(seller)["items"]
    assert entry["request_id"] == built.request_id
    assert (entry["label"], entry["trust_score"]) == ("need_more_evidence", 61)
    assert [item["label"] for item in entry["items"]] == ["trusted", "need_more_evidence", "not_photo_verified"]
    assert [item["group"] for item in entry["items"]][2] == "not_verifiable"


def test_label_and_score_are_null_until_every_item_has_a_label(seller: Seller) -> None:
    build_request(seller, lines=[done("trusted", 95), open_item()], status="assessing")
    (entry,) = inbox(seller)["items"]
    assert entry["label"] is None
    assert entry["trust_score"] is None
    assert entry["items"][0]["label"] == "trusted"
    assert entry["items"][1]["label"] is None


def test_the_score_is_null_when_no_item_has_one(seller: Seller) -> None:
    """A request of group (c) items only has a label and no score. It is not in the default inbox."""
    build_request(seller, lines=[Line(group="not_verifiable"), Line(group="not_verifiable")])
    (entry,) = inbox(seller, label="not_photo_verified")["items"]
    assert (entry["label"], entry["trust_score"]) == ("not_photo_verified", None)


def test_the_default_inbox_has_only_requests_with_a_group_a_or_b_item(seller: Seller) -> None:
    only_c = build_request(seller, lines=[Line(group="not_verifiable")])
    wrong_item = build_request(seller, lines=[Line(group="wrong_item", label="trusted", score=90, verdict=True)])
    mixed = build_request(seller, lines=[Line(group="not_verifiable"), done("trusted", 90)])
    shown = ids_of(inbox(seller))
    assert only_c.request_id not in shown
    assert set(shown) == {wrong_item.request_id, mixed.request_id}


def test_label_returns_the_requests_with_at_least_one_item_of_that_label(seller: Seller) -> None:
    fake = build_request(seller, lines=[done("suspected_fake", 10), done("trusted", 95)])
    trusted_only = build_request(seller, lines=[done("trusted", 95)])
    unlabelled = build_request(seller, lines=[open_item()], status="assessing")
    assert ids_of(inbox(seller, label="suspected_fake")) == [fake.request_id]
    assert set(ids_of(inbox(seller, label="trusted"))) == {fake.request_id, trusted_only.request_id}
    assert unlabelled.request_id not in ids_of(inbox(seller, label="trusted"))
    assert ids_of(inbox(seller, label="need_more_evidence")) == []


def test_label_not_photo_verified_is_the_tab_of_group_c_requests(seller: Seller) -> None:
    only_c = build_request(seller, lines=[Line(group="not_verifiable")])
    mixed = build_request(seller, lines=[Line(group="not_verifiable"), done("trusted", 90)])
    build_request(seller, lines=[done("trusted", 90)])
    assert set(ids_of(inbox(seller, label="not_photo_verified"))) == {only_c.request_id, mixed.request_id}


def test_status_filters_further(seller: Seller) -> None:
    ready = build_request(seller, lines=[done("trusted", 90)], status="ready")
    human = build_request(seller, lines=[done("trusted", 90)], status="needs_human")
    build_request(seller, lines=[open_item()], status="capturing")
    assert ids_of(inbox(seller, status="needs_human")) == [human.request_id]
    assert ids_of(inbox(seller, label="trusted", status="ready")) == [ready.request_id]


def test_the_summary_carries_the_mismatch_flag_the_sample_flag_and_the_decision(seller: Seller) -> None:
    build_request(seller, lines=[Line(label="trusted", score=90, verdict=True, mismatch=True, decision="refund")])
    build_request(seller, lines=[done("trusted", 90)], is_sample=True)
    entries = {entry["is_sample"]: entry for entry in inbox(seller)["items"]}
    assert entries[False]["product_mismatch"] is True
    assert entries[False]["items"][0]["decision"] == "refund"
    assert entries[True]["product_mismatch"] is False
    assert entries[True]["items"][0]["decision"] is None


def test_an_unknown_label_or_status_is_a_400(seller: Seller) -> None:
    for query in ({"label": "fake"}, {"status": "done"}):
        response = call("GET", "/api/seller/requests", cookie=seller.cookie, query=query)
        assert response["statusCode"] == 400
        assert error_code(response) == "validation_failed"


def test_an_empty_inbox_is_an_empty_list(seller: Seller) -> None:
    assert inbox(seller) == {"items": []}


def test_a_shop_sees_only_its_own_requests(seller: Seller, other_seller: Seller) -> None:
    mine = build_request(seller, lines=[done("trusted", 90)])
    theirs = build_request(other_seller, lines=[done("trusted", 90)])
    assert ids_of(inbox(seller)) == [mine.request_id]
    assert ids_of(inbox(other_seller)) == [theirs.request_id]


def test_the_inbox_needs_a_session() -> None:
    response = call("GET", "/api/seller/requests")
    assert response["statusCode"] == 401
    assert error_code(response) == "unauthenticated"


def test_an_empty_label_or_status_is_the_same_as_none(seller: Seller) -> None:
    mine = build_request(seller, lines=[done("trusted", 90)])
    build_request(seller, lines=[Line(group="not_verifiable")])
    assert ids_of(inbox(seller, label="", status="")) == [mine.request_id]
    assert ids_of(inbox(seller, label="", status="ready")) == [mine.request_id]


def test_a_group_c_item_listed_with_a_wrong_stored_label_is_not_photo_verified(seller: Seller) -> None:
    from app import db

    built = build_request(seller, lines=[Line(group="not_verifiable")])
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET #it[0].#l = :l",
        ExpressionAttributeNames={"#it": "items", "#l": "label"},
        ExpressionAttributeValues={":l": "trusted"},
    )
    assert ids_of(inbox(seller, label="trusted")) == []
    (entry,) = inbox(seller, label="not_photo_verified")["items"]
    assert entry["items"][0]["label"] == "not_photo_verified"
    assert entry["label"] == "not_photo_verified"


def test_a_ready_request_without_a_label_sorts_with_needs_human(seller: Seller, fake_clock: FakeClock) -> None:
    trusted = build_request(seller, lines=[done("trusted", 90)])
    fake_clock.advance(60)
    unlabelled = build_request(seller, lines=[open_item()], status="ready")
    fake_clock.advance(60)
    assessing = build_request(seller, lines=[open_item()], status="assessing")
    fake_clock.advance(60)
    fake = build_request(seller, lines=[done("suspected_fake", 10)])
    assert ids_of(inbox(seller)) == [unlabelled.request_id, fake.request_id, trusted.request_id, assessing.request_id]
