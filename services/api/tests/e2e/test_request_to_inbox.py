"""One request from the buyer's submit to the seller's inbox (C3b): (20), (24) to (26), the pipeline, (13) and (14).

It runs on moto with `FakeAiClient` and calls `pipeline.handler` with the payload `RecordingPipelineTrigger` recorded.
It is the test that catches a row C2c writes in one shape and C3a reads in another.
"""

from __future__ import annotations

from typing import Any

import pytest

from app import pipeline
from app.ai_client import ASSESS, AiUnavailable, FakeAiClient
from app.pipeline_trigger import RecordingPipelineTrigger
from app.schemas.generated import ComplaintGroup
from tests.capture.helpers import make_shop, many_lines, play_all, start
from tests.contract_schema import assert_matches_schema
from tests.events import json_body
from tests.seller_helpers import call

pytestmark = pytest.mark.usefixtures("_moto")


def test_a_request_goes_from_the_buyer_to_the_seller_inbox(
    fake_ai: FakeAiClient, trigger: RecordingPipelineTrigger
) -> None:
    shop = make_shop(["Coc su", "Coc su", "Dia su"])
    fake_ai.groups["i3"] = ComplaintGroup.not_verifiable
    started = start(shop)  # (20)
    steps = play_all(started)  # (24) to (26), until the last beat says `done`
    assert steps[-1]["next"] == "done"

    inbox_before = json_body(call("GET", "/api/seller/requests", cookie=shop.seller.cookie))
    assert [row["status"] for row in inbox_before["items"]] == ["assessing"]

    assert len(trigger.invocations) == 1
    result: Any = pipeline.handler(trigger.invocations[0], None)
    assert result == {"result": "ready"}
    assert fake_ai.calls[ASSESS] == 2  # the two photographed lines; the (c) line is not assessed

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
