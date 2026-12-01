"""T04: after the session moves to the phone, `BuyerSession.items` still carries the quantities."""

from __future__ import annotations

import pytest

from tests.capture.helpers import Started, buyer_call, cookie_of, get_session, make_shop, next_beat, start
from tests.contract_schema import assert_matches_schema
from tests.events import json_body

pytestmark = pytest.mark.usefixtures("_moto")


def test_the_redeem_response_and_later_reads_on_the_phone_have_the_items_with_quantities() -> None:
    desktop = start(make_shop(["Cốc sứ trắng", "Đĩa sứ"], quantities=[3, 2]))
    on_desktop = json_body(get_session(desktop))["items"]
    assert on_desktop == [{"item_label": "Cốc sứ trắng", "quantity": 3}, {"item_label": "Đĩa sứ", "quantity": 2}]

    created = buyer_call("POST", "/api/buyer/session/handoff", cookie=desktop.cookie)
    token = json_body(created)["handoff_url"].split("#", 1)[1]
    redeemed = buyer_call("POST", "/api/buyer/handoff/redeem", body={"token": token})
    assert redeemed["statusCode"] == 200, redeemed["body"]
    redeemed_body = json_body(redeemed)
    assert_matches_schema("buyer_session", redeemed_body)
    assert redeemed_body["items"] == on_desktop

    phone = Started(desktop.shop, desktop.request_id, cookie_of(redeemed))
    assert json_body(get_session(phone))["items"] == on_desktop
    beat = json_body(next_beat(phone))
    assert beat["item_quantities"] == [3, 2]
