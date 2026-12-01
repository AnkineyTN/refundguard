"""T04: the quantity of every photographed line is in `BuyerSession.items` and `BeatView.item_quantities`."""

from __future__ import annotations

import json

import pytest

from app import db
from app.ai_client import FakeAiClient
from app.schemas.generated import ComplaintGroup
from tests.capture.helpers import (
    complete,
    get_session,
    make_shop,
    next_beat,
    put_frames,
    start,
)
from tests.contract_schema import assert_matches_schema
from tests.events import json_body

pytestmark = pytest.mark.usefixtures("_moto")


def test_a_line_of_quantity_3_is_in_the_session_and_in_every_beat_that_names_it() -> None:
    started = start(make_shop(["Cốc sứ trắng", "Đĩa sứ"], quantities=[3, 1]))
    session = json_body(get_session(started))
    assert_matches_schema("buyer_session", session)
    assert session["items"] == [
        {"item_label": "Cốc sứ trắng", "quantity": 3},
        {"item_label": "Đĩa sứ", "quantity": 1},
    ]
    overview = json_body(next_beat(started))
    assert_matches_schema("beat_view", overview)
    assert overview["item_labels"] == ["Cốc sứ trắng", "Đĩa sứ"]
    assert overview["item_quantities"] == [3, 1]
    put_frames(started, 1, 1)
    complete(started, 1, 1)
    closeup = json_body(next_beat(started))
    assert_matches_schema("beat_view", closeup)
    assert closeup["item_labels"] == ["Cốc sứ trắng"] and closeup["item_quantities"] == [3]
    # The session read while that beat runs still lists every line, and its current beat has the quantities too.
    running = json_body(get_session(started))
    assert running["items"] == session["items"]
    assert running["current_beat"]["item_quantities"] == [3]


def test_the_session_lists_every_photographed_line_and_only_those(fake_ai: FakeAiClient) -> None:
    shop = make_shop(["Cốc sứ trắng", "Đĩa sứ", "Bát men lam"], quantities=[2, 5, 4])
    fake_ai.groups[shop.item_ids[1]] = ComplaintGroup.not_verifiable
    started = start(shop)
    items = json_body(get_session(started))["items"]
    assert items == [
        {"item_label": "Cốc sứ trắng", "quantity": 2},
        {"item_label": "Bát men lam", "quantity": 4},
    ]


def test_the_list_is_the_same_whichever_line_gets_the_rotate_beat(fake_ai: FakeAiClient) -> None:
    """`items` has no field that depends on the rotate beat, and the rotate line is not marked anywhere."""
    lists: list[list[dict[str, object]]] = []
    for number, rotate in enumerate(("i1", "i2")):
        fake_ai.rotate_item_id = rotate
        shop = make_shop(["Cốc sứ trắng", "Đĩa sứ"], quantities=[3, 2], order_code=f"DH-ROT{number}XXXX")
        session = json_body(get_session(start(shop)))
        lists.append(session["items"])
        assert "rotate" not in json.dumps(session)
    assert lists[0] == lists[1]


def test_a_line_saved_before_quantity_existed_is_one_unit() -> None:
    started = start(make_shop(["Cốc sứ trắng", "Đĩa sứ"], quantities=[3, 2]))
    row = db.get_item("requests", {"shop_id": started.shop.shop_id, "request_id": started.request_id})
    assert row is not None
    for line in row["items"]:
        del line["quantity"]
    db.table("requests").put_item(Item=row)
    session = json_body(get_session(started))
    assert_matches_schema("buyer_session", session)
    assert [item["quantity"] for item in session["items"]] == [1, 1]
    beat = json_body(next_beat(started))
    assert_matches_schema("beat_view", beat)
    assert beat["item_quantities"] == [1, 1]


def test_quantities_follow_the_order_of_the_beat_labels() -> None:
    started = start(make_shop(["Cốc sứ trắng", "Đĩa sứ", "Bát men lam"], quantities=[7, 1, 99]))
    beat = json_body(next_beat(started))
    assert beat["item_labels"] == ["Cốc sứ trắng", "Đĩa sứ", "Bát men lam"]
    assert beat["item_quantities"] == [7, 1, 99]
