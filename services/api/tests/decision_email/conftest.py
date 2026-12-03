"""Fixtures and helpers of the decision email tests (E2): a seller, requests built straight into moto, endpoint 15.

Every test here runs with the email switched on (stage `dev` for the mailer only) and a pretend SMTP server; a test
that needs it off calls `mail_on.set(...)` again.
"""

from __future__ import annotations

from typing import Any

import pytest

from app import db
from tests.events import json_body
from tests.fake_clock import FakeClock
from tests.inbox.conftest import BUYER_EMAIL, BUYER_NAME, Built, Line, build_request
from tests.mail_helpers import MailSetup, Outbox
from tests.seller_helpers import PHONE, Seller, call, make_seller

SELLER_NOTE = "Ghi chú riêng của người bán."


@pytest.fixture(autouse=True)
def _mail(mail_on: MailSetup, fake_clock: FakeClock) -> MailSetup:
    return mail_on


@pytest.fixture
def seller() -> Seller:
    return make_seller()


def decide(seller: Seller, request_id: str, **decisions: str) -> dict[str, Any]:
    """`decide(seller, rid, i1="refund", i2="request_more_evidence")`; every entry has the note `SELLER_NOTE`."""
    items = [{"item_id": item_id, "decision": value, "note": SELLER_NOTE} for item_id, value in decisions.items()]
    return call("POST", f"/api/seller/requests/{request_id}/decision", body={"items": items}, cookie=seller.cookie)


def clear_decisions(seller: Seller, request_id: str, *item_ids: str) -> None:
    """(F5) An item is decided once, so a test that needs many rounds on one line clears its decision first: the row
    goes back to what the submit wrote (`decision: NULL`), as if the request had been reopened and sent again."""
    for item_id in item_ids:
        db.table("requests").update_item(
            Key={"shop_id": seller.shop_id, "request_id": request_id},
            UpdateExpression=f"SET #it[{int(item_id.removeprefix('i')) - 1}].#d = :none",
            ExpressionAttributeNames={"#it": "items", "#d": "decision"},
            ExpressionAttributeValues={":none": None},
        )


def decide_again(seller: Seller, request_id: str, **decisions: str) -> dict[str, Any]:
    """`decide` on lines that may already have a decision: it is cleared first (`clear_decisions`)."""
    clear_decisions(seller, request_id, *decisions)
    return decide(seller, request_id, **decisions)


def two_lines(seller: Seller, **changes: Any) -> Built:
    return build_request(
        seller,
        lines=[Line(label="trusted", score=90, verdict=True, quantity=2), Line(label="need_more_evidence", score=60)],
        **changes,
    )


def emails_of(response: dict[str, Any]) -> list[dict[str, Any]]:
    assert response["statusCode"] == 200, response["body"]
    emails: list[dict[str, Any]] = json_body(response).get("emails", [])
    return emails


def stored(built: Built) -> dict[str, Any]:
    row = db.get_item("requests", {"shop_id": built.shop_id, "request_id": built.request_id})
    assert row is not None
    return row


def set_buyer_email(built: Built, address: str) -> None:
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET buyer_email = :e",
        ExpressionAttributeValues={":e": address},
    )


def seller_phone_forms(phone: str) -> tuple[str, ...]:
    """The seller's phone as it may be written: `0912345678` and `+84912345678`."""
    return phone, "+84" + phone.removeprefix("0")


def assert_no_personal_data(text: str, built: Built) -> None:
    for secret in (built.order_code, BUYER_NAME, BUYER_EMAIL, SELLER_NOTE, "Ghi chú cũ", "trust", "điểm"):
        assert secret not in text, secret
    for form in seller_phone_forms(PHONE):  # the code never puts it in a mail; this stops a regression
        assert form not in text, form


__all__ = [
    "BUYER_EMAIL",
    "BUYER_NAME",
    "SELLER_NOTE",
    "Built",
    "Line",
    "MailSetup",
    "Outbox",
    "assert_no_personal_data",
    "clear_decisions",
    "decide",
    "decide_again",
    "emails_of",
    "set_buyer_email",
    "stored",
    "two_lines",
]
