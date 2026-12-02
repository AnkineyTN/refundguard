"""Sending the decision email: failures, the second attempt, the 6 second budget, the limits, the switch (E2)."""

from __future__ import annotations

import logging
import smtplib
from typing import Any

import pytest
from boto3.dynamodb.conditions import Key

from app import clock, db, mailer, rate_limit
from app.config import Settings
from app.schemas.generated import DecisionEmailErrorCode, DecisionEmailStatus
from tests.decision_email.conftest import (
    BUYER_EMAIL,
    Built,
    MailSetup,
    Outbox,
    decide,
    decide_again,
    emails_of,
    set_buyer_email,
    stored,
    two_lines,
)
from tests.fake_clock import FakeClock
from tests.inbox.conftest import get_detail
from tests.mail_helpers import SERVER_TEXT, Attempt, auth_error, disconnected
from tests.seller_helpers import Seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")

_UNSENT = "Chưa gửi được email. Nội dung vẫn lưu ở đây."


def only(response: dict[str, Any]) -> dict[str, Any]:
    records = emails_of(response)
    assert len(records) == 1
    return records[0]


def audit_actions(built: Built) -> list[tuple[str, str]]:
    page = db.table("audit_log").query(KeyConditionExpression=Key("request_id").eq(built.request_id))
    return [(str(row["action"]), str(row["detail_vi"])) for row in page["Items"]]


def counter(kind: str, scope: str) -> int:
    return rate_limit.used(kind, scope, clock.epoch_s())


def stored_attempts(built: Built) -> int:
    return int(stored(built)["emails"][-1]["attempts"])


# ------------------------------------------------------------------------------------------------ errors


def test_a_login_error_is_smtp_auth_and_the_decision_is_still_saved(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="login", error=auth_error()))
    built = two_lines(seller)
    response = decide(seller, built.request_id, i1="refund")
    record = only(response)
    assert record["status"] == "failed" and record["error_vi"] == _UNSENT
    assert stored(built)["emails"][0]["error_code"] == "smtp_auth"
    assert stored_attempts(built) == 1 and len(outbox.connections) == 1  # no retry for a refused login
    assert stored(built)["items"][0]["decision"]["decision"] == "refund"
    assert ("email_failed", "Chưa gửi được email quyết định cho 1 sản phẩm.") in audit_actions(built)


def test_a_missing_ssm_parameter_is_smtp_auth_not_a_500(seller: Seller, outbox: Outbox, mail_on: MailSetup) -> None:
    settings = mail_on.set(STAGE="prod")  # no parameters under /thatkhong/prod/
    assert settings.smtp_sender_param == "/thatkhong/prod/smtp-sender"
    built = two_lines(seller)
    record = only(decide(seller, built.request_id, i1="refund"))
    assert record["status"] == "failed"
    assert stored(built)["emails"][0]["error_code"] == "smtp_auth"
    assert not outbox.connections


def test_one_missing_parameter_is_enough(seller: Seller, outbox: Outbox, mail_on: MailSetup) -> None:
    settings = mail_on.set(STAGE="prod")
    mail_on.ssm(settings, password=None)  # the sender only
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["error_code"] == "smtp_auth" and not outbox.connections


def test_a_refused_recipient_is_smtp_rejected_and_not_tried_again(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(rcpt_code=550))
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["error_code"] == "smtp_rejected"
    assert len(outbox.connections) == 1 and not outbox.messages


def test_a_4xx_answer_is_smtp_unavailable_and_is_tried_again(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(rcpt_code=451), Attempt(rcpt_code=451))
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["error_code"] == "smtp_unavailable"
    assert stored_attempts(built) == 2 and len(outbox.connections) == 2


def test_a_5xx_response_exception_is_smtp_rejected(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="mail", error=smtplib.SMTPSenderRefused(553, SERVER_TEXT, "x@example.net")))
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["error_code"] == "smtp_rejected"


# ------------------------------------------------------------------------------------------------ retry


def test_a_connection_error_then_a_good_attempt_is_sent_with_two_attempts(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="starttls", error=disconnected()))
    built = two_lines(seller)
    record = only(decide(seller, built.request_id, i1="refund"))
    assert record["status"] == "sent"
    assert stored_attempts(built) == 2 and len(outbox.connections) == 2
    assert len(outbox.messages) == 1
    assert all(connection.closed for connection in outbox.connections)
    assert ("email_sent", "Đã gửi email quyết định cho 1 sản phẩm.") in audit_actions(built)


def test_two_connection_errors_end_in_smtp_unavailable_after_two_attempts(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="connect", error=OSError("no route")), Attempt(fail_at="ehlo", error=disconnected()))
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["error_code"] == "smtp_unavailable"
    assert stored_attempts(built) == 2 and len(outbox.connections) == 2


def test_an_error_inside_data_is_not_tried_again(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="data", error=disconnected()))
    built = two_lines(seller)
    record = only(decide(seller, built.request_id, i1="refund"))
    assert record["status"] == "failed"
    assert stored(built)["emails"][0]["error_code"] == "smtp_unavailable"
    assert stored_attempts(built) == 1 and len(outbox.connections) == 1
    assert len(outbox.messages) == 1  # the body may have gone out: a second try could have sent it twice


def test_a_timeout_inside_data_is_not_tried_again_either(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(fail_at="data", error=TimeoutError("timed out")))
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored_attempts(built) == 1 and len(outbox.connections) == 1


# ------------------------------------------------------------------------------------------- the clock


def test_the_6_seconds_are_for_the_whole_attempt_and_a_slow_step_ends_it(seller: Seller, outbox: Outbox) -> None:
    # connect 2 s, EHLO 2 s, STARTTLS 2.5 s: no single step is slow, the sum passes 6 s before AUTH.
    slow = {"connect": 2.0, "ehlo": 2.0, "starttls": 2.5}
    outbox.script(Attempt(seconds=slow))
    built = two_lines(seller)
    record = only(decide(seller, built.request_id, i1="refund"))
    assert record["status"] == "sent"  # the second attempt is clean
    assert stored_attempts(built) == 2
    assert "login" not in outbox.steps[: outbox.steps.index("starttls") + 2]  # the first attempt stopped before AUTH
    assert outbox.steps.count("login") == 1


def test_every_step_gets_only_the_time_that_is_left(seller: Seller, outbox: Outbox) -> None:
    outbox.script(Attempt(seconds={"connect": 1.0, "ehlo": 1.5, "starttls": 1.0, "login": 0.5}))
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    # The socket timeout before each step is what is left of the 6 seconds, not 6 seconds again.
    assert outbox.connections[0].timeouts == pytest.approx([6.0, 5.0, 3.5, 2.5, 1.0, 0.5, 0.5, 0.5])


def test_a_budget_spent_in_the_first_attempt_with_less_than_9_seconds_left_gives_no_second_attempt(
    seller: Seller, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_take = mailer._take_places

    def slow_take(*args: Any, **kwargs: Any) -> Any:
        outbox.mono.advance(21.0)  # earlier steps of the request have used 21 of the 29 seconds
        return real_take(*args, **kwargs)

    monkeypatch.setattr(mailer, "_take_places", slow_take)
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))  # a failure that would be tried again
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["error_code"] == "smtp_unavailable"
    assert stored_attempts(built) == 1 and len(outbox.connections) == 1


def test_a_second_attempt_is_opened_when_exactly_9_seconds_are_left(
    seller: Seller, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_take = mailer._take_places

    def slow_take(*args: Any, **kwargs: Any) -> Any:
        outbox.mono.advance(20.0)  # 29 - 20 = 9 seconds left
        return real_take(*args, **kwargs)

    monkeypatch.setattr(mailer, "_take_places", slow_take)
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    built = two_lines(seller)
    assert only(decide(seller, built.request_id, i1="refund"))["status"] == "sent"
    assert stored_attempts(built) == 2


def test_send_does_not_retry_below_9_seconds_whatever_the_error(outbox: Outbox) -> None:
    credentials = mailer.Credentials(sender="a@example.net", password="x")
    outbox.script(Attempt(fail_at="ehlo", error=disconnected()))
    result = mailer.send(credentials, "b@example.com", b"x", request_remaining_s=lambda: 8.9)
    assert result.attempts == 1 and result.error_code is not None and len(outbox.connections) == 1


# ------------------------------------------------------------------------------------------------ limits


def test_the_51st_email_of_a_shop_is_rate_limited_shop(seller: Seller, outbox: Outbox, fake_clock: FakeClock) -> None:
    built = two_lines(seller)
    db.table("counters").update_item(
        Key={"counter_key": rate_limit.counter_key(rate_limit.EMAILS, built.shop_id, fake_clock.epoch_s)},
        UpdateExpression="SET #c = :n",
        ExpressionAttributeNames={"#c": "count"},
        ExpressionAttributeValues={":n": 49},
    )
    assert only(decide(seller, built.request_id, i1="refund"))["status"] == "sent"  # the 50th
    assert counter(rate_limit.EMAILS, built.shop_id) == 50
    records = emails_of(decide(seller, built.request_id, i2="refund"))  # the 51st
    assert records[1]["status"] == "failed"
    assert records[1]["error_vi"] == "Đã chạm giới hạn email hôm nay."
    assert stored(built)["emails"][1]["error_code"] == "rate_limited_shop"
    assert stored(built)["emails"][1]["attempts"] == 0
    assert len(outbox.connections) == 1  # no connection for the 51st
    assert counter(rate_limit.EMAILS, built.shop_id) == 50
    assert stored(built)["items"][1]["decision"]["decision"] == "refund"  # the decision stays


def test_the_limit_of_a_shop_does_not_stop_another_shop(seller: Seller, outbox: Outbox) -> None:
    from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, make_seller

    other = make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")
    mine, theirs = two_lines(seller), two_lines(other)
    assert only(decide(seller, mine.request_id, i1="refund"))["status"] == "sent"
    assert only(decide(other, theirs.request_id, i1="refund"))["status"] == "sent"
    assert counter(rate_limit.EMAILS, mine.shop_id) == 1 and counter(rate_limit.EMAILS, theirs.shop_id) == 1


def test_the_6th_email_to_one_person_is_rate_limited_recipient_however_the_address_is_written(
    seller: Seller, outbox: Outbox
) -> None:
    built = two_lines(seller)
    # The stored address is lower case (contract `email`), so the spellings here are what the stored form can be.
    spellings = ["x@gmail.com", "x+1@gmail.com", "x@googlemail.com", "x+news@gmail.com", "x@gmail.com"]
    for spelling in spellings:
        set_buyer_email(built, spelling)
        records = emails_of(decide_again(seller, built.request_id, i1="refund"))
        assert records[-1]["status"] == "sent", spelling
    set_buyer_email(built, "x+later@googlemail.com")
    records = emails_of(decide_again(seller, built.request_id, i1="reject"))
    assert len(records) == 6 and records[-1]["status"] == "failed"
    assert stored(built)["emails"][5]["error_code"] == "rate_limited_recipient"
    assert len(outbox.connections) == 5
    assert counter(rate_limit.EMAILS, built.shop_id) == 6  # the shop place of the 6th was taken first


def test_places_taken_for_other_spellings_of_one_address_count_together(seller: Seller, mail_on: MailSetup) -> None:
    settings = mail_on.set(RATE_EMAILS_PER_SHOP_DAY="100")
    for group in (
        ["x@gmail.com", "X+1@Gmail.com", "x@googlemail.com", "X@GMAIL.COM", "x+news@gmail.com"],
        ["xy@gmail.com", "x.y@googlemail.com", "X.Y+1@Gmail.com", "XY@GMAIL.COM", "x.y@gmail.com"],
    ):
        for spelling in group:
            assert mailer._take_places("shop-1", spelling, settings) is None, spelling
        assert mailer._take_places(
            "shop-1", "X.Y@Googlemail.com" if group[0] == "xy@gmail.com" else "X+9@Gmail.com", settings
        ) == (DecisionEmailErrorCode.rate_limited_recipient)
    assert mailer._take_places("shop-1", "someone.else@gmail.com", settings) is None
    assert mailer._take_places("shop-1", "a.b@example.com", settings) is None  # outside Gmail dots are part of the name
    assert mailer._take_places("shop-1", "ab@example.com", settings) is None


def test_the_recipient_limit_counts_the_address_as_a_keyed_hash_and_never_as_text(seller: Seller) -> None:
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    page = db.table("counters").scan()["Items"]
    keys = [str(row["counter_key"]) for row in page]
    assert any(key.startswith("email_to#") for key in keys)
    assert not any("example.com" in key or "lan.pham" in key for key in keys)


def test_places_are_not_given_back_when_smtp_fails(seller: Seller, outbox: Outbox) -> None:
    outbox.script(*(Attempt(fail_at="login", error=auth_error()) for _ in range(5)))
    built = two_lines(seller)
    for _ in range(5):
        assert emails_of(decide_again(seller, built.request_id, i1="refund"))[-1]["status"] == "failed"
    assert counter(rate_limit.EMAILS, built.shop_id) == 5
    records = emails_of(decide_again(seller, built.request_id, i1="reject"))
    assert stored(built)["emails"][5]["error_code"] == "rate_limited_recipient"  # 5 failures used the 5 places
    assert records[-1]["status"] == "failed" and len(outbox.connections) == 5


# ------------------------------------------------------------------------------------------------ the switch


def test_stage_local_saves_not_sent_and_opens_nothing(seller: Seller, outbox: Outbox, mail_on: MailSetup) -> None:
    mail_on.set(STAGE="local")
    built = two_lines(seller)
    record = only(decide(seller, built.request_id, i1="refund"))
    assert record["status"] == "not_sent" and record["error_vi"] == "Chế độ thử: email không được gửi."
    assert record["sent_at"] is None
    assert not outbox.connections and not outbox.opened
    assert counter(rate_limit.EMAILS, built.shop_id) == 0  # no place taken
    assert all(action != "email_sent" and action != "email_failed" for action, _ in audit_actions(built))


def test_the_switch_off_saves_not_sent_even_on_a_deployed_stage(
    seller: Seller, outbox: Outbox, mail_on: MailSetup
) -> None:
    settings = mail_on.set(STAGE="prod", EMAIL_SENDING_ENABLED="false")
    assert not settings.sends_email
    built = two_lines(seller)
    assert only(decide(seller, built.request_id, i1="refund"))["status"] == "not_sent"
    assert not outbox.connections


def test_the_switch_on_at_stage_local_still_sends_nothing(seller: Seller, outbox: Outbox, mail_on: MailSetup) -> None:
    settings = mail_on.set(STAGE="local", EMAIL_SENDING_ENABLED="true")
    assert not settings.sends_email
    built = two_lines(seller)
    assert only(decide(seller, built.request_id, i1="refund"))["status"] == "not_sent"
    assert not outbox.connections


def test_the_default_settings_send_on_a_deployed_stage_and_open_gmail_on_587(seller: Seller, outbox: Outbox) -> None:
    settings = Settings.from_env({"STAGE": "prod"})
    assert settings.sends_email and (settings.smtp_host, settings.smtp_port) == ("smtp.gmail.com", 587)
    assert (settings.rate_emails_per_shop_day, settings.rate_emails_per_recipient_day) == (50, 5)
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert outbox.opened == [("smtp.gmail.com", 587)]
    assert outbox.steps == ["connect", "ehlo", "starttls", "ehlo", "login", "mail", "rcpt", "data"]


# ------------------------------------------------------------------------------------- stored and read


def test_the_list_keeps_20_records_and_drops_the_oldest(seller: Seller, outbox: Outbox, mail_on: MailSetup) -> None:
    mail_on.set(RATE_EMAILS_PER_SHOP_DAY="100", RATE_EMAILS_PER_RECIPIENT_DAY="100")
    built = two_lines(seller)
    for n in range(21):
        records = emails_of(decide_again(seller, built.request_id, i1="refund" if n % 2 else "reject"))
        assert records[-1]["status"] == "sent", n
    ids = [record["email_id"] for record in get_detail(seller, built.request_id)["emails"]]
    assert ids == [f"{built.request_id}-{n}" for n in range(2, 22)]
    assert stored(built)["decision_rounds"] == 21
    assert len(outbox.messages) == 21


def test_a_full_list_that_has_a_pending_record_still_takes_the_new_one(seller: Seller, outbox: Outbox) -> None:
    built = two_lines(seller)
    now = clock.iso_utc(clock.now())
    old = [
        {
            "email_id": f"{built.request_id}-{n}",
            "round": n,
            "created_at": now,
            "item_ids": ["i1"],
            "subject": "s",
            "body_text": "b",
            "status": "pending" if n == 7 else "sent",
            "error_code": None,
            "attempts": 0,
            "sent_at": None,
        }
        for n in range(1, 21)
    ]
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET emails = :e, decision_rounds = :r",
        ExpressionAttributeValues={":e": old, ":r": 20},
    )
    records = emails_of(decide(seller, built.request_id, i1="refund"))
    assert [r["email_id"] for r in records][-1] == f"{built.request_id}-21" and len(records) == 20
    assert records[-1]["status"] == "sent"
    assert [r["status"] for r in records].count("pending") == 1  # the one still in flight is kept as it was


def test_a_pending_record_older_than_2_minutes_is_read_as_failed_and_not_written_back(
    seller: Seller, fake_clock: FakeClock
) -> None:
    built = two_lines(seller)
    created = clock.iso_utc(clock.now())
    db.table("requests").update_item(
        Key={"shop_id": built.shop_id, "request_id": built.request_id},
        UpdateExpression="SET emails = :e, decision_rounds = :r",
        ExpressionAttributeValues={
            ":e": [
                {
                    "email_id": f"{built.request_id}-1",
                    "round": 1,
                    "created_at": created,
                    "item_ids": ["i1"],
                    "subject": "s",
                    "body_text": "b",
                    "status": "pending",
                    "error_code": None,
                    "attempts": 0,
                    "sent_at": None,
                }
            ],
            ":r": 1,
        },
    )
    from tests.seller_helpers import call

    def view() -> dict[str, Any]:
        return emails_of(call("GET", f"/api/seller/requests/{built.request_id}", cookie=seller.cookie))[0]

    fake_clock.advance(119)
    assert view()["status"] == "pending" and view()["error_vi"] is None
    fake_clock.advance(2)
    late = view()
    assert late["status"] == "failed" and late["error_vi"] == _UNSENT
    assert stored(built)["emails"][0]["status"] == "pending"  # read as failed, never written back


def test_a_record_that_is_no_longer_pending_is_not_written_over(seller: Seller) -> None:
    built = two_lines(seller)
    only(decide(seller, built.request_id, i1="refund"))
    assert stored(built)["emails"][0]["status"] == "sent"
    saved = mailer._finish(
        built.shop_id,
        built.request_id,
        f"{built.request_id}-1",
        status=DecisionEmailStatus.failed,
        error_code=None,
        attempts=1,
    )
    assert saved is False
    assert stored(built)["emails"][0]["status"] == "sent"


# ------------------------------------------------------------------------------------------------ logs


def test_nothing_in_the_logs_holds_an_address_the_text_of_the_mail_or_the_server_answer(
    seller: Seller, outbox: Outbox, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)  # the root: botocore's DEBUG lines quote whole DynamoDB items, and are not ours
    caplog.set_level(logging.DEBUG, logger="app")
    outbox.script(
        Attempt(fail_at="login", error=auth_error()),
        Attempt(fail_at="rcpt", error=smtplib.SMTPRecipientsRefused({BUYER_EMAIL: (550, SERVER_TEXT)})),
        Attempt(fail_at="data", error=disconnected()),
        Attempt(fail_at="ehlo", error=disconnected()),
        Attempt(fail_at="ehlo", error=OSError(f"{BUYER_EMAIL} {SERVER_TEXT.decode()}")),
    )
    built = two_lines(seller)
    texts = []
    for _ in range(4):
        records = emails_of(decide_again(seller, built.request_id, i1="refund"))
        texts.append(records[-1]["body_text"])
    logged = caplog.text + "\n".join(record.getMessage() for record in caplog.records)
    for forbidden in (BUYER_EMAIL, "lan.pham", "example.com", "Username and Password", "not accepted", "5.7.8"):
        assert forbidden not in logged, forbidden
    for text in texts:
        for line in text.splitlines():
            if line.strip():
                assert line not in logged
    for record in caplog.records:
        if record.name == "app.mailer":
            assert record.getMessage().startswith("decision_email_result request_id=")
            assert "shop_id=" in record.getMessage() and "error_code=" in record.getMessage()
            assert "attempts=" in record.getMessage()
    assert any(record.name == "app.mailer" for record in caplog.records)
    for _action, detail in audit_actions(built):
        assert "example.com" not in detail and "@" not in detail
