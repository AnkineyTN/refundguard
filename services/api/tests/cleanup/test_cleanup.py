"""Endpoints 17 and 27 (api.md): "Xóa ngay", the frames deleted mid-session, and the hard cap in the middle of a session."""

from __future__ import annotations

import json
from typing import Any

import boto3
import pytest

from app import clock, cost, db
from app.ai_client import FakeAiClient
from app.config import get_settings
from app.schemas.generated import BeatCompleteRequest
from tests.capture.helpers import (
    Started,
    buyer_call,
    complete,
    make_shop,
    many_lines,
    next_beat,
    play,
    play_all,
    put_frames,
    request_row,
    session_row,
    start,
    submit,
    upload_urls,
)
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.seller_helpers import call

pytestmark = pytest.mark.usefixtures("_moto")


def keys(prefix: str) -> list[str]:
    client = boto3.client("s3", region_name=get_settings().aws_region)
    listing = client.list_objects_v2(Bucket=get_settings().media_bucket, Prefix=prefix)
    return sorted(entry["Key"] for entry in listing.get("Contents", []))


def frame_keys(started: Started) -> list[str]:
    return keys(f"frames/{started.shop.shop_id}/{started.request_id}/")


def put_sample(shop_id: str) -> str:
    key = f"samples/{shop_id}/sample-1.jpg"
    boto3.client("s3", region_name=get_settings().aws_region).put_object(
        Bucket=get_settings().media_bucket, Key=key, Body=b"\xff\xd8", ContentType="image/jpeg"
    )
    return key


def audit_rows(request_id: str) -> list[dict[str, Any]]:
    rows = db.table("audit_log").query(
        KeyConditionExpression="request_id = :r", ExpressionAttributeValues={":r": request_id}
    )["Items"]
    return [row for row in sorted(rows, key=lambda row: str(row["at_event"])) if row["action"] == "frames_deleted"]


def seller_delete(started: Started, cookie: str | None = None) -> dict[str, object]:
    return call(
        "DELETE",
        f"/api/seller/requests/{started.request_id}/frames",
        cookie=started.shop.seller.cookie if cookie is None else cookie,
    )


def buyer_delete(started: Started) -> dict[str, object]:
    return buyer_call("DELETE", "/api/buyer/session/frames", cookie=started.cookie)


def assert_no_frame_left(started: Started) -> None:
    row = request_row(started)
    assert row["frames_deleted"] is True
    assert "s3_key" not in json.dumps(row["capture"], default=str)
    assert all(attempt["frames"] == [] for beat in row["capture"] for attempt in beat["attempts"])


@pytest.fixture
def captured() -> Started:
    """A one-line request whose capture is complete: 3 beats, 3 frames each, plus a sample and the reference image."""
    started = start(make_shop(many_lines(1)))
    play_all(started)
    return started


# ----------------------------------------------------------------------------------- seller (17)


def test_the_seller_deletes_every_frame_and_keeps_references_and_samples(captured: Started) -> None:
    shop_id = captured.shop.shop_id
    sample = put_sample(shop_id)
    references = keys(f"references/{shop_id}/")
    assert len(frame_keys(captured)) >= 9 and references

    response = seller_delete(captured)
    assert response["statusCode"] == 200, response["body"]
    detail = json_body(response)
    assert_matches_schema("request_detail", detail)
    assert detail["frames_deleted"] is True
    assert detail["capture"] and all(
        attempt["frames"] == [] for beat in detail["capture"] for attempt in beat["attempts"]
    )
    assert all(
        image["s3_key"].startswith("references/") for item in detail["items"] for image in item["evidence_images"]
    )

    assert frame_keys(captured) == []
    assert keys(f"references/{shop_id}/") == references
    assert keys("samples/") == [sample]
    assert_no_frame_left(captured)
    [line] = audit_rows(captured.request_id)
    assert line["actor"] == "seller"
    assert detail["log"][-1]["action"] == "frames_deleted" and detail["log"][-1]["actor"] == "seller"


def test_deleting_again_is_a_200_with_one_log_line(captured: Started) -> None:
    assert seller_delete(captured)["statusCode"] == 200
    again = seller_delete(captured)
    assert again["statusCode"] == 200 and json_body(again)["frames_deleted"] is True
    assert len(audit_rows(captured.request_id)) == 1


def test_a_frame_uploaded_after_the_first_delete_goes_with_the_second(captured: Started) -> None:
    assert seller_delete(captured)["statusCode"] == 200
    put_frames(captured, 1, 1)
    assert len(frame_keys(captured)) == 3
    assert seller_delete(captured)["statusCode"] == 200
    assert frame_keys(captured) == []


def test_shop_b_cannot_delete_the_frames_of_shop_a(captured: Started) -> None:
    other = start(make_shop(many_lines(1), order_code="DH-ZZZZZZ"))
    play_all(other)
    before = frame_keys(captured)
    response = seller_delete(captured, cookie=other.shop.seller.cookie)
    assert response["statusCode"] == 404 and error_code(response) == "not_found"
    assert frame_keys(captured) == before
    assert request_row(captured)["frames_deleted"] is False
    assert audit_rows(captured.request_id) == []


def test_an_unknown_or_malformed_request_is_404(captured: Started) -> None:
    for request_id in ("01HZZZZZZZZZZZZZZZZZZZZZZZ", "not-an-id", "..%2F"):
        response = call("DELETE", f"/api/seller/requests/{request_id}/frames", cookie=captured.shop.seller.cookie)
        assert response["statusCode"] == 404


def test_the_seller_must_be_logged_in(captured: Started) -> None:
    response = call("DELETE", f"/api/seller/requests/{captured.request_id}/frames")
    assert response["statusCode"] == 401
    assert len(frame_keys(captured)) >= 9


def test_a_request_without_a_capture_session_is_deleted_too() -> None:
    """The session row may be gone (it expires), or the request never had one: the seller can still delete."""
    started = start(make_shop(many_lines(1)))
    play_all(started)
    db.table("capture_sessions").delete_item(Key={"request_id": started.request_id})
    response = seller_delete(started)
    assert response["statusCode"] == 200 and frame_keys(started) == []


# ------------------------------------------------------------------------------------ buyer (27)


def test_the_buyer_deletes_the_frames_of_the_request_in_the_cookie(captured: Started) -> None:
    shop_id = captured.shop.shop_id
    sample = put_sample(shop_id)
    references = keys(f"references/{shop_id}/")
    response = buyer_delete(captured)
    assert response["statusCode"] == 204 and not response.get("body")
    assert frame_keys(captured) == []
    assert keys(f"references/{shop_id}/") == references and keys("samples/") == [sample]
    assert_no_frame_left(captured)
    [line] = audit_rows(captured.request_id)
    assert line["actor"] == "buyer"
    assert buyer_delete(captured)["statusCode"] == 204  # again: still 204
    assert len(audit_rows(captured.request_id)) == 1


def test_the_buyer_only_deletes_their_own_request(captured: Started) -> None:
    other = start(make_shop(many_lines(1), order_code="DH-YYYYYY"))
    play_all(other)
    assert buyer_delete(other)["statusCode"] == 204
    assert len(frame_keys(captured)) >= 9  # the other request is untouched
    assert request_row(captured)["frames_deleted"] is False


def test_the_buyer_needs_the_cookie() -> None:
    assert buyer_call("DELETE", "/api/buyer/session/frames")["statusCode"] == 401
    assert buyer_call("DELETE", "/api/buyer/session/frames", cookie="forged.value")["statusCode"] == 401


def test_the_buyer_can_delete_while_the_request_is_assessing(captured: Started) -> None:
    assert request_row(captured)["status"] == "assessing"
    assert buyer_delete(captured)["statusCode"] == 204
    assert request_row(captured)["status"] == "assessing"  # the pipeline (C3b) decides what a missing frame means


# ------------------------------------------------------------------------- deleted in mid-session


@pytest.mark.parametrize("who", ["buyer", "seller"])
def test_a_session_summary_never_puts_a_deleted_frame_back(who: str) -> None:
    started = start(make_shop(many_lines(1)))
    first = play(started)
    assert first["statusCode"] == 200
    assert "s3_key" in json.dumps(request_row(started)["capture"], default=str)  # the summary had frames before

    assert (buyer_delete(started) if who == "buyer" else seller_delete(started))["statusCode"] in (200, 204)
    assert frame_keys(started) == []
    assert_no_frame_left(started)

    second = play(started)  # the buyer goes on with the next beat
    assert second["statusCode"] == 200, second["body"]
    row = request_row(started)
    assert row["frames_deleted"] is True
    assert "s3_key" not in json.dumps(row["capture"], default=str)
    assert [beat["status"] for beat in row["capture"]][:2] == ["passed", "passed"]  # the rest of the summary is kept
    assert all(attempt["frames"] == [] for beat in row["capture"] for attempt in beat["attempts"])
    assert session_row(started)["frames_deleted"] is True


def test_the_summary_of_a_finished_capture_after_a_delete_has_no_keys() -> None:
    started = start(make_shop(many_lines(1)))
    play(started)
    assert buyer_delete(started)["statusCode"] == 204
    while True:
        response = play(started)
        assert response["statusCode"] == 200, response["body"]
        if json_body(response)["next"] == "done":
            break
    row = request_row(started)
    assert row["status"] == "assessing" and "s3_key" not in json.dumps(row["capture"], default=str)


def test_a_write_prepared_before_the_delete_cannot_put_a_key_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """The delete raises the session's `rev`, so a call that loaded the session earlier loses the race (409)."""
    from app import capture_session

    started = start(make_shop(many_lines(1)))
    shown = next_beat(started)
    assert shown["statusCode"] == 200
    put_frames(started, 1, 1)
    old = capture_session.LoadedSession(
        row=session_row(started),
        shop_id=started.shop.shop_id,
        request_id=started.request_id,
        dev=str(session_row(started)["device_nonce"]),
        now=clock.now(),
    )
    assert buyer_delete(started)["statusCode"] == 204
    monkeypatch.setattr(capture_session, "_check_frames", lambda _keys: None)  # the call had already passed this check
    from app.errors import HttpError

    with pytest.raises(HttpError) as raised:
        capture_session.complete_beat(old, 1, _body())
    assert raised.value.status == 409
    assert "s3_key" not in json.dumps(request_row(started)["capture"], default=str)


def _body() -> BeatCompleteRequest:
    from tests.capture.helpers import CAPTURE_META

    return BeatCompleteRequest.model_validate({"attempt": 1, "capture_meta": CAPTURE_META})


# ------------------------------------------------------------------------ the hard cap mid-session


def test_a_session_in_progress_goes_on_when_the_hard_cap_is_reached(fake_ai: FakeAiClient) -> None:
    started = start(make_shop(many_lines(2)))
    first = play(started)
    assert first["statusCode"] == 200

    db.table("counters").put_item(
        Item={"counter_key": cost.counter_key(), "cost_usd_micros": 5_000_000, "llm_calls": 9}
    )
    assert cost.hard_cap_reached(get_settings())

    # A new request is refused, and calls no model ...
    calls_before = fake_ai.total_calls
    refused = submit(make_shop(many_lines(1), order_code="DH-QQQQQQ"))
    assert refused["statusCode"] == 503 and error_code(refused) == "daily_cap_reached"
    assert fake_ai.total_calls == calls_before

    # ... while the running session still shows the next beat, hands out upload URLs and checks the frames.
    shown = next_beat(started)
    assert shown["statusCode"] == 200, shown["body"]
    view = json_body(shown)
    assert upload_urls(started, view["index"])["statusCode"] == 200
    put_frames(started, view["index"], view["attempt"])
    checked = complete(started, view["index"], view["attempt"])
    assert checked["statusCode"] == 200 and json_body(checked)["outcome"] == "pass"
    assert fake_ai.calls["check_beat"] >= 2
