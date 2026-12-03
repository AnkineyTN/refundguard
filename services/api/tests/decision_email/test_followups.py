"""E3: the follow-ups of the E2 review. A failed audit line never breaks endpoint 15, the second SMTP attempt follows the
time the Lambda really has left, and the phone of the seller never reaches a mail."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from app import audit, deadline
from app.main import handler
from app.schemas.generated import LogAction
from tests.decision_email.conftest import (
    BUYER_EMAIL,
    SELLER_NOTE,
    Built,
    Outbox,
    assert_no_personal_data,
    clear_decisions,
    decide,
    emails_of,
    seller_phone_forms,
    stored,
    two_lines,
)
from tests.events import api_event
from tests.mail_helpers import Attempt, disconnected
from tests.seller_helpers import COOKIE, PHONE, Seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")


class Context:
    """The part of a Lambda context the handler reads."""

    aws_request_id = "test-request"

    def __init__(self, remaining_ms: int) -> None:
        self._remaining_ms = remaining_ms

    def get_remaining_time_in_millis(self) -> int:
        return self._remaining_ms


def decide_with(seller: Seller, built: Built, context: object) -> dict[str, Any]:
    clear_decisions(seller, built.request_id, "i1")  # (F5) the same line is decided in every call of these tests
    body = {"items": [{"item_id": "i1", "decision": "refund", "note": SELLER_NOTE}]}
    event = api_event(
        "POST",
        f"/api/seller/requests/{built.request_id}/decision",
        body=body,
        cookies=[f"{COOKIE}={seller.cookie}"],
    )
    return handler(event, context)


def attempts_of(built: Built) -> int:
    return int(stored(built)["emails"][-1]["attempts"])


# ------------------------------------------------------------------------------------------ the audit line


def test_a_failed_decision_audit_line_does_not_break_endpoint_15(
    seller: Seller, outbox: Outbox, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    real_record = audit.record

    def failing(shop_id: str, request_id: str, actor: Any, action: Any, detail_vi: str | None) -> None:
        if LogAction(action) == LogAction.decision_recorded:
            raise RuntimeError(f"cannot write the log of {BUYER_EMAIL}")
        real_record(shop_id, request_id, actor, action, detail_vi)

    monkeypatch.setattr(audit, "record", failing)
    caplog.set_level(logging.INFO)
    built = two_lines(seller)
    response = decide(seller, built.request_id, i1="refund")
    records = emails_of(response)  # 200
    assert len(records) == 1 and records[0]["status"] == "sent"
    assert stored(built)["items"][0]["decision"]["decision"] == "refund"
    assert stored(built)["emails"][0]["status"] == "sent"
    assert len(outbox.messages) == 1
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "audit_write_failed" in logged
    assert BUYER_EMAIL not in logged and "lan.pham" not in logged


# ----------------------------------------------------------------------------------- time left of the Lambda


def test_with_8_seconds_left_a_connection_error_is_not_tried_again(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    built = two_lines(seller)
    response = decide_with(seller, built, Context(8000))
    assert response["statusCode"] == 200, response["body"]
    assert attempts_of(built) == 1 and len(outbox.connections) == 1
    assert stored(built)["emails"][0]["error_code"] == "smtp_unavailable"


def test_with_20_seconds_left_a_connection_error_is_tried_again(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    built = two_lines(seller)
    response = decide_with(seller, built, Context(20000))
    assert response["statusCode"] == 200, response["body"]
    assert attempts_of(built) == 2 and len(outbox.connections) == 2
    assert json.loads(response["body"])["emails"][0]["status"] == "sent"


def test_without_a_context_the_old_count_from_the_start_of_the_request_stays(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    built = two_lines(seller)
    assert decide_with(seller, built, None)["statusCode"] == 200
    assert attempts_of(built) == 2


def test_a_context_that_cannot_say_has_no_deadline(seller: Seller, outbox: Outbox) -> None:
    class Broken:
        def get_remaining_time_in_millis(self) -> int:
            raise RuntimeError("no")

    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    built = two_lines(seller)
    assert decide_with(seller, built, Broken())["statusCode"] == 200
    assert attempts_of(built) == 2


def test_the_deadline_of_one_invocation_does_not_reach_the_next(seller: Seller, outbox: Outbox) -> None:
    built = two_lines(seller)
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    assert decide_with(seller, built, Context(8000))["statusCode"] == 200
    assert attempts_of(built) == 1
    assert deadline.remaining_s() is None  # reset when the invocation ended

    # The same handler, a second invocation with plenty of time: it must use its own time, not the 8 seconds before.
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    assert decide_with(seller, built, Context(25000))["statusCode"] == 200
    assert attempts_of(built) == 2
    assert deadline.remaining_s() is None

    # And a third one without a context: no deadline is left over from the 25 seconds either.
    assert decide_with(seller, built, None)["statusCode"] == 200
    assert deadline.remaining_s() is None


def test_the_deadline_is_reset_even_when_the_request_fails(seller: Seller) -> None:
    response = handler(api_event("GET", "/api/no/such/route"), Context(5000))
    assert response["statusCode"] == 404
    assert deadline.remaining_s() is None


# ----------------------------------------------------------------------------------------- the seller phone


def test_assert_no_personal_data_catches_the_phone_of_the_seller(seller: Seller) -> None:
    built = two_lines(seller)
    assert seller.phone == PHONE
    for form in seller_phone_forms(seller.phone):
        with pytest.raises(AssertionError):
            assert_no_personal_data(f"Liên hệ shop qua số {form} nhé.", built)
    assert "+84912345678" in seller_phone_forms(seller.phone)
    assert_no_personal_data("Một thư không có số điện thoại nào.", built)
