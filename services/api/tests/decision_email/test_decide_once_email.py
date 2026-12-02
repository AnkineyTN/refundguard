"""A decision refused with `409 already_decided` sends no email and makes no record (F5)."""

from __future__ import annotations

import pytest

from tests.decision_email.conftest import Outbox, decide, stored, two_lines
from tests.events import error_code
from tests.seller_helpers import Seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")


def test_the_second_decision_on_an_item_sends_no_new_email(seller: Seller, outbox: Outbox) -> None:
    built = two_lines(seller)
    assert decide(seller, built.request_id, i1="refund")["statusCode"] == 200
    before = stored(built)
    assert len(outbox.messages) == 1

    answer = decide(seller, built.request_id, i1="reject")

    assert answer["statusCode"] == 409 and error_code(answer) == "already_decided"
    row = stored(built)
    assert row["decision_rounds"] == before["decision_rounds"] == 1
    assert row["emails"] == before["emails"]
    assert row["items"][0]["decision"] == before["items"][0]["decision"]
    assert len(outbox.messages) == 1 and len(outbox.connections) == 1


def test_a_body_with_a_decided_item_sends_nothing_for_the_undecided_one(seller: Seller, outbox: Outbox) -> None:
    built = two_lines(seller)
    assert decide(seller, built.request_id, i1="refund")["statusCode"] == 200

    answer = decide(seller, built.request_id, i2="reject", i1="reject")

    assert answer["statusCode"] == 409 and error_code(answer) == "already_decided"
    assert stored(built)["items"][1]["decision"] is None
    assert stored(built)["decision_rounds"] == 1
    assert len(outbox.messages) == 1
