"""One request from the buyer's submit to the seller's inbox (C3b): (20), (24) to (26), the pipeline, (13) and (14).

It runs on moto with `FakeAiClient` and calls `pipeline.handler` with the payload `RecordingPipelineTrigger` recorded.
It is the test that catches a row C2c writes in one shape and C3a reads in another.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import unquote, urlparse

import boto3
import pytest

from app import db, pipeline
from app.ai_client import ASSESS, AiUnavailable, FakeAiClient
from app.config import get_settings
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import ComplaintGroup
from tests.capture.helpers import (
    AWAITS_C3C,
    Started,
    complete,
    make_shop,
    many_lines,
    next_beat,
    play_all,
    start,
    upload_urls,
)
from tests.contract_schema import assert_matches_schema
from tests.events import json_body
from tests.seller_helpers import call

pytestmark = pytest.mark.usefixtures("_moto")


def _key_of(url: str) -> str:
    """The S3 key a presigned URL writes to (the path after the bucket host or the bucket segment)."""
    path = unquote(urlparse(url).path)
    return path[path.index("frames/") :]


def play_through_endpoint_25(started: Started) -> tuple[list[dict[str, Any]], set[str]]:
    """Like `play_all`, but the frames go to the keys that (25) hands out, not to keys the test builds itself."""
    s3 = boto3.client("s3", region_name=get_settings().aws_region)
    issued: set[str] = set()
    results: list[dict[str, Any]] = []
    while True:
        shown = next_beat(started)
        assert shown["statusCode"] == 200, shown["body"]
        view = json_body(shown)
        urls = upload_urls(started, view["index"])  # (25)
        assert urls["statusCode"] == 200, urls["body"]
        for frame in json_body(urls)["frames"]:
            key = _key_of(frame["upload_url"])
            issued.add(key)
            s3.put_object(Bucket=get_settings().media_bucket, Key=key, Body=b"\xff" * 20, ContentType="image/jpeg")
        response = complete(started, view["index"], view["attempt"])  # (26)
        assert response["statusCode"] == 200, response["body"]
        results.append(json_body(response))
        if results[-1]["next"] == "done":
            return results, issued


def _frame_keys_of(request: Any) -> set[str]:
    return {key for beat in request.input.beats for attempt in beat.attempts for key in attempt.frame_keys} | set(
        request.input.sibling_closeup_keys
    )


def _send_and_assess(fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger) -> tuple[Any, Started, set[str]]:
    """(20) to (26) and the pipeline, for an order whose first line has a quantity of 3 and whose third line is (c)."""
    shop = make_shop(["Bánh", "Đĩa sứ", "Bình sứ"], quantities=[3, 1, 1])
    fake_ai.groups["i3"] = ComplaintGroup.not_verifiable
    started = start(shop)  # (20)
    stored = db.get_item("requests", {"shop_id": shop.shop_id, "request_id": started.request_id})
    assert stored is not None
    assert [(i["quantity"], i["line_value_vnd"]) for i in stored["items"]] == [(3, 360_000), (1, 120_000), (1, 120_000)]
    order = db.get_item("orders", {"shop_id": shop.shop_id, "order_code": shop.order_code})
    assert order is not None and order["has_requests"] is True
    steps, issued = play_through_endpoint_25(started)  # (24) to (26), until the last beat says `done`
    assert steps[-1]["next"] == "done"
    assert len(trigger.invocations) == 1
    result: Any = pipeline.handler(trigger.invocations[0], None)
    assert result == {"result": "ready"}
    assert fake_ai.calls[ASSESS] == 2  # the two photographed lines; the (c) line is not assessed
    sent = [_frame_keys_of(request) for request in fake_ai.requests[ASSESS]]
    assert all(keys and keys <= issued for keys in sent)  # every frame the AI is told about came from (25)
    return shop, started, issued


def test_a_line_with_a_quantity_goes_through_capture_and_assessment(
    fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    shop, started, _ = _send_and_assess(fake_ai, trigger)
    stored = db.get_item("requests", {"shop_id": shop.shop_id, "request_id": started.request_id})
    assert stored is not None and stored["status"] == "ready" and stored["label"] == "not_photo_verified"
    assert [item["label"] for item in stored["items"]] == ["trusted", "trusted", "not_photo_verified"]
    assert {request.input.item_label for request in fake_ai.requests[ASSESS]} == {"Bánh", "Đĩa sứ"}


@AWAITS_C3C
def test_a_request_goes_from_the_buyer_to_the_seller_inbox(
    fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    shop, started, _ = _send_and_assess(fake_ai, trigger)

    inbox = json_body(call("GET", "/api/seller/requests", cookie=shop.seller.cookie))  # (13)
    assert len(inbox["items"]) == 1
    summary = inbox["items"][0]
    assert summary["request_id"] == started.request_id and summary["status"] == "ready"
    assert summary["label"] == "not_photo_verified"  # the (c) line ranks below trusted
    assert summary["trust_score"] == 93
    assert [(i["item_id"], i["label"], i["trust_score"]) for i in summary["items"]] == [
        ("i1", "trusted", 93),
        ("i2", "trusted", 93),
        ("i3", "not_photo_verified", None),
    ]

    response = call("GET", f"/api/seller/requests/{started.request_id}", cookie=shop.seller.cookie)  # (14)
    assert response["statusCode"] == 200, response["body"]
    detail = json_body(response)
    assert_matches_schema("request_detail", detail)
    assert detail["status"] == "ready"
    assert detail["label"] == "not_photo_verified" and detail["trust_score"] == 93
    verdicts = {item["item_id"]: item["verdict"] for item in detail["items"]}
    assert verdicts["i1"]["item_id"] == "i1" and verdicts["i2"]["item_id"] == "i2" and verdicts["i3"] is None
    assert [beat["status"] for beat in detail["capture"]] == ["passed"] * len(detail["capture"])
    assert [entry["action"] for entry in detail["log"]][-1] == "assessment_ready"


@AWAITS_C3C
def test_a_failed_unit_shows_as_needs_human_and_the_other_verdicts_stay(
    fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASSESS_CONCURRENCY", "1")
    shop = make_shop(many_lines(3))
    started = start(shop)
    play_all(started)
    fake_ai.fail_next(ASSESS, AiUnavailable("down"))
    assert pipeline.handler(trigger.invocations[-1], None) == {"result": "needs_human"}

    detail = json_body(call("GET", f"/api/seller/requests/{started.request_id}", cookie=shop.seller.cookie))
    assert_matches_schema("request_detail", detail)
    assert detail["status"] == "needs_human" and detail["label"] is None
    assert [item["verdict"] is not None for item in detail["items"]] == [False, True, True]

    inbox = json_body(call("GET", "/api/seller/requests", query={"status": "needs_human"}, cookie=shop.seller.cookie))
    assert [row["request_id"] for row in inbox["items"]] == [started.request_id]
