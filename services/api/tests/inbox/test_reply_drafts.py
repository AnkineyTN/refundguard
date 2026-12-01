"""Shop link in the "request more evidence" reply draft (C2g): added when read, never stored."""

from __future__ import annotations

from typing import Any

import pytest

from app.replies import drafts_for_seller
from tests.events import json_body
from tests.inbox.conftest import Line, build_request, get_detail, request_row
from tests.seller_helpers import Seller, call

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

BASE = "https://d111111abcdef8.cloudfront.net"
SHOP = "01KB2X8M1C3D5F7H9J2K4M6N8P"
DRAFTS = {"refund": "Hoàn.", "reject": "Từ chối.", "request_more_evidence": "Chụp thêm giúp shop nhé."}


@pytest.fixture(autouse=True)
def public_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)


def test_only_the_more_evidence_draft_gets_the_link() -> None:
    result = drafts_for_seller(DRAFTS, SHOP)
    assert result is not None
    assert result["request_more_evidence"] == f"Chụp thêm giúp shop nhé. Link: {BASE}/s/{SHOP}"
    assert result["refund"] == DRAFTS["refund"]
    assert result["reject"] == DRAFTS["reject"]
    assert DRAFTS["request_more_evidence"] == "Chụp thêm giúp shop nhé."  # the input is not changed


def test_the_link_is_not_added_twice() -> None:
    once = drafts_for_seller(DRAFTS, SHOP)
    assert once is not None
    assert drafts_for_seller(once, SHOP) == once
    assert once["request_more_evidence"].count(f"{BASE}/s/{SHOP}") == 1


def test_null_drafts_give_null() -> None:
    assert drafts_for_seller(None, SHOP) is None


def test_a_trailing_slash_of_the_base_url_gives_one_slash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE + "/")
    result = drafts_for_seller(DRAFTS, SHOP)
    assert result is not None
    assert result["request_more_evidence"].endswith(f" Link: {BASE}/s/{SHOP}")


def test_the_page_and_the_decision_answer_carry_the_link_and_the_stored_row_is_unchanged(seller: Seller) -> None:
    built = build_request(seller, lines=[Line(label="trusted", score=93, verdict=True), Line(group="not_verifiable")])
    before = request_row(built.shop_id, built.request_id)
    stored = before["items"][0]["verdict"]["reply_drafts"]
    page = get_detail(seller, built.request_id)
    drafts: dict[str, Any] = page["items"][0]["verdict"]["reply_drafts"]
    assert drafts["request_more_evidence"] == f"{stored['request_more_evidence']} Link: {BASE}/s/{built.shop_id}"
    assert drafts["refund"] == stored["refund"]
    assert drafts["reject"] == stored["reject"]
    assert page["items"][1]["verdict"] is None

    body = {"items": [{"item_id": "i1", "decision": "refund", "note": None}]}
    response = call("POST", f"/api/seller/requests/{built.request_id}/decision", body=body, cookie=seller.cookie)
    assert response["statusCode"] == 200, response["body"]
    assert json_body(response)["items"][0]["verdict"]["reply_drafts"] == drafts

    after = request_row(built.shop_id, built.request_id)
    assert after["items"][0]["verdict"] == before["items"][0]["verdict"]
