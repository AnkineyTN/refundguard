"""F3: a capture past its 30 minutes ends as `capture_expired` and frees its order lines on every read, even when the
buyer never comes back (api.md sections 5 and 6, data.md "Hạn chụp")."""

from __future__ import annotations

from typing import Any

import pytest

from app import capture_session, clock, db
from tests.capture.helpers import (
    Started,
    buyer_call,
    get_session,
    make_shop,
    many_lines,
    order_row,
    request_row,
    session_row,
    start,
    submit,
)
from tests.capture.test_capture_flow import audit_actions
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import call

pytestmark = pytest.mark.usefixtures("_moto")

PAST_30_MIN = 31 * 60


@pytest.fixture
def two_lines() -> Started:
    """A request for the first of two lines: the second line stays free."""
    shop = make_shop(many_lines(2))
    return start(shop, shop.item_ids[:1])


def seller_get(started: Started, path: str, **query: str) -> dict[str, Any]:
    response = call("GET", path, cookie=started.shop.seller.cookie, query=query or None)
    assert response["statusCode"] == 200, response["body"]
    body: dict[str, Any] = json_body(response)
    return body


def locks(started: Started) -> dict[str, str]:
    return dict(order_row(started.shop).get("active_requests") or {})


def lookup_lines(started: Started) -> dict[str, bool]:
    response = buyer_call(
        "POST", f"/api/buyer/shops/{started.shop.shop_id}/order-lookup", body={"order_code": started.shop.order_code}
    )
    assert response["statusCode"] == 200, response["body"]
    return {item["item_id"]: item["has_active_request"] for item in json_body(response)["items"]}


def set_request(started: Started, **fields: Any) -> None:
    names = {f"#f{n}": key for n, key in enumerate(fields)}
    db.table("requests").update_item(
        Key={"shop_id": started.shop.shop_id, "request_id": started.request_id},
        UpdateExpression="SET " + ", ".join(f"#f{n} = :v{n}" for n in range(len(fields))),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues={f":v{n}": value for n, value in enumerate(fields.values())},
    )


# ------------------------------------------------------------------------- the seller's reads end the capture


def test_the_inbox_shows_capture_expired_and_frees_the_line(two_lines: Started, fake_clock: FakeClock) -> None:
    assert locks(two_lines) != {}
    fake_clock.advance(PAST_30_MIN)
    for query in ({}, {"order_code": two_lines.shop.order_code}):
        body = seller_get(two_lines, "/api/seller/requests", **query)
        assert [(row["request_id"], row["status"]) for row in body["items"]] == [
            (two_lines.request_id, "capture_expired")
        ]
    assert locks(two_lines) == {}
    assert request_row(two_lines)["status"] == "capture_expired"
    assert session_row(two_lines)["status"] == "expired"
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


def test_the_verdict_page_shows_capture_expired(two_lines: Started, fake_clock: FakeClock) -> None:
    fake_clock.advance(PAST_30_MIN)
    body = seller_get(two_lines, f"/api/seller/requests/{two_lines.request_id}")
    assert_matches_schema("request_detail", body)
    assert body["status"] == "capture_expired"
    assert locks(two_lines) == {}
    seller_get(two_lines, f"/api/seller/requests/{two_lines.request_id}")  # a second read changes nothing
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


def test_the_order_list_shows_the_line_free_after_the_capture_ran_out(
    two_lines: Started, fake_clock: FakeClock
) -> None:
    before = seller_get(two_lines, "/api/seller/orders")["items"][0]["active_requests"]
    assert [ref["status"] for ref in before] == ["capturing"]
    fake_clock.advance(PAST_30_MIN)
    assert seller_get(two_lines, "/api/seller/orders")["items"][0]["active_requests"] == []
    assert locks(two_lines) == {}
    assert request_row(two_lines)["status"] == "capture_expired"


# -------------------------------------------------------------------------------------- the buyer's reads


def test_the_order_lookup_shows_the_line_as_free(two_lines: Started, fake_clock: FakeClock) -> None:
    first, second = two_lines.shop.item_ids
    assert lookup_lines(two_lines) == {first: True, second: False}
    fake_clock.advance(PAST_30_MIN)
    assert lookup_lines(two_lines) == {first: False, second: False}
    assert request_row(two_lines)["status"] == "capture_expired"
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


def test_the_buyer_can_send_again_without_a_reopen(two_lines: Started, fake_clock: FakeClock) -> None:
    first = two_lines.shop.item_ids[0]
    assert error_code(submit(two_lines.shop, [first])) == "request_exists"  # still capturing: locked
    fake_clock.advance(PAST_30_MIN)
    response = submit(two_lines.shop, [first])
    assert response["statusCode"] == 201, response["body"]
    assert json_body(response)["capture_required"] is True
    assert request_row(two_lines)["status"] == "capture_expired"
    new_lock = locks(two_lines)[first]
    assert new_lock != two_lines.request_id  # the line is held by the new request
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


def test_the_buyer_calling_the_session_after_the_deadline_is_refused_and_frees_the_line(
    two_lines: Started, fake_clock: FakeClock
) -> None:
    fake_clock.advance(PAST_30_MIN)
    response = get_session(two_lines)
    assert response["statusCode"] == 410 and error_code(response) == "session_expired"
    assert request_row(two_lines)["status"] == "capture_expired"
    assert locks(two_lines) == {}
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


# ------------------------------------------------------------------------------------- what is left alone


def test_a_capture_still_inside_its_30_minutes_changes_nothing(two_lines: Started, fake_clock: FakeClock) -> None:
    fake_clock.advance(29 * 60)
    assert seller_get(two_lines, "/api/seller/requests")["items"][0]["status"] == "capturing"
    assert seller_get(two_lines, f"/api/seller/requests/{two_lines.request_id}")["status"] == "capturing"
    assert lookup_lines(two_lines)[two_lines.shop.item_ids[0]] is True
    assert error_code(submit(two_lines.shop, two_lines.shop.item_ids[:1])) == "request_exists"
    assert locks(two_lines) == {two_lines.shop.item_ids[0]: two_lines.request_id}
    assert session_row(two_lines)["status"] == "open"
    assert "capture_expired" not in audit_actions(two_lines.request_id)


def test_the_request_still_ends_when_the_session_row_is_gone(two_lines: Started, fake_clock: FakeClock) -> None:
    db.table("capture_sessions").delete_item(Key={"request_id": two_lines.request_id})  # its TTL ran out
    before = request_row(two_lines)["capture"]
    fake_clock.advance(PAST_30_MIN)
    assert seller_get(two_lines, f"/api/seller/requests/{two_lines.request_id}")["status"] == "capture_expired"
    assert locks(two_lines) == {}
    assert request_row(two_lines)["capture"] == before
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


def test_a_line_another_request_locked_again_is_not_freed(two_lines: Started, fake_clock: FakeClock) -> None:
    first = two_lines.shop.item_ids[0]
    other = "01KB2Y3J6Q8W4N5T7V9XAC0DEF"
    db.table("orders").update_item(
        Key={"shop_id": two_lines.shop.shop_id, "order_code": two_lines.shop.order_code},
        UpdateExpression="SET active_requests.#i = :other",
        ExpressionAttributeNames={"#i": first},
        ExpressionAttributeValues={":other": other},
    )
    fake_clock.advance(PAST_30_MIN)
    assert seller_get(two_lines, f"/api/seller/requests/{two_lines.request_id}")["status"] == "capture_expired"
    assert locks(two_lines) == {first: other}


def test_two_reads_at_once_end_the_capture_once(two_lines: Started, fake_clock: FakeClock) -> None:
    """Both readers hold the row as it was before either wrote: the loser meets the condition and reads again."""
    stale = request_row(two_lines)
    fake_clock.advance(PAST_30_MIN)
    now = clock.now()
    winner = capture_session.expire_if_due(dict(stale), now)
    loser = capture_session.expire_if_due(dict(stale), now)
    assert winner["status"] == loser["status"] == "capture_expired"
    assert winner["updated_at"] == loser["updated_at"]
    assert locks(two_lines) == {}
    assert audit_actions(two_lines.request_id).count("capture_expired") == 1


@pytest.mark.parametrize("status", ["assessing", "awaiting_extra", "ready", "reopened"])
def test_a_request_that_is_not_capturing_is_left_alone(two_lines: Started, fake_clock: FakeClock, status: str) -> None:
    set_request(two_lines, status=status)
    fake_clock.advance(PAST_30_MIN)
    assert seller_get(two_lines, "/api/seller/requests")["items"][0]["status"] == status
    assert seller_get(two_lines, f"/api/seller/requests/{two_lines.request_id}")["status"] == status
    seller_get(two_lines, "/api/seller/orders")
    lookup_lines(two_lines)
    assert request_row(two_lines)["status"] == status
    assert locks(two_lines) == {two_lines.shop.item_ids[0]: two_lines.request_id}
    assert session_row(two_lines)["status"] == "open"
    assert "capture_expired" not in audit_actions(two_lines.request_id)
