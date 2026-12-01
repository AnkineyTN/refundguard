"""What the decision email says, to whom, and what it never says (E2; api.md "Email quyết định cho người mua")."""

from __future__ import annotations

import json

import pytest

from app import accounts, decision_email
from app.schemas.generated import SellerDecision
from tests.contract_schema import assert_matches_schema
from tests.decision_email.conftest import (
    SELLER_NOTE,
    Built,
    MailSetup,
    Outbox,
    assert_no_personal_data,
    decide,
    emails_of,
    stored,
    two_lines,
)
from tests.events import json_body
from tests.mail_helpers import SENDER
from tests.seller_helpers import Seller

pytestmark = pytest.mark.usefixtures("tables", "session_key", "media_bucket")


def test_one_decision_round_makes_one_sent_email_with_the_lines_of_that_round(seller: Seller, outbox: Outbox) -> None:
    built = two_lines(seller)
    response = decide(seller, built.request_id, i1="refund", i2="request_more_evidence")
    assert response["statusCode"] == 200, response["body"]
    assert_matches_schema("request_detail", json_body(response))

    records = emails_of(response)
    assert len(records) == 1
    record = records[0]
    assert record["email_id"] == f"{built.request_id}-1"
    assert record["status"] == "sent"
    assert record["error_vi"] is None
    assert record["sent_at"] is not None
    assert record["item_ids"] == ["i1", "i2"]
    assert len(outbox.messages) == 1 and len(outbox.connections) == 1

    text = record["body_text"]
    shop_url = accounts.profile_for_shop(built.shop_id).shop_url
    assert record["subject"] == "Gốm Lan Bát Tràng đã xử lý yêu cầu hoàn hàng của bạn"
    assert "Sản phẩm 1 (số lượng 2): shop đồng ý hoàn tiền 200.000 ₫." in text
    assert "Sản phẩm 2: shop cần thêm ảnh." in text
    assert shop_url in text and "nhập lại mã đơn" in text
    assert "Tổng tiền hoàn: 200.000 ₫." in text
    assert_no_personal_data(text, built)
    assert_no_personal_data(record["subject"], built)

    sent = outbox.messages[0]
    assert sent.text().replace("\r\n", "\n").strip() == text
    assert sent.recipient == "lan.pham@example.com"
    assert_no_personal_data(sent.text(), built)
    assert_no_personal_data(str(sent.parsed()["Subject"]), built)  # decoded: the encoded form hides nothing either


def test_the_stored_record_has_no_address_and_the_view_has_no_address_either(seller: Seller) -> None:
    built = two_lines(seller)
    response = decide(seller, built.request_id, i1="refund")
    record = stored(built)["emails"][0]
    assert "to" not in record and "recipient" not in record and "buyer_email" not in record
    assert "example.com" not in json.dumps(emails_of(response))
    assert set(emails_of(response)[0]) == {
        "email_id",
        "created_at",
        "item_ids",
        "status",
        "error_vi",
        "subject",
        "body_text",
        "sent_at",
    }


def test_a_reject_only_round_has_no_refund_total(seller: Seller) -> None:
    built = two_lines(seller)
    text = emails_of(decide(seller, built.request_id, i2="reject"))[0]["body_text"]
    assert "shop chưa đủ căn cứ để hoàn tiền" in text
    assert "Tổng tiền hoàn" not in text


def test_the_second_decision_on_a_decided_item_is_an_update_with_its_own_email(seller: Seller) -> None:
    built = two_lines(seller)
    first = emails_of(decide(seller, built.request_id, i1="refund"))[0]
    second = emails_of(decide(seller, built.request_id, i1="reject"))
    assert [record["email_id"] for record in second] == [f"{built.request_id}-1", f"{built.request_id}-2"]
    assert first["subject"].endswith("đã xử lý yêu cầu hoàn hàng của bạn")
    assert second[1]["subject"] == "Gốm Lan Bát Tràng đã cập nhật quyết định cho yêu cầu hoàn hàng của bạn"
    assert second[1]["item_ids"] == ["i1"]


def test_a_first_decision_for_another_item_in_round_two_is_still_processed_not_updated(seller: Seller) -> None:
    built = two_lines(seller)
    decide(seller, built.request_id, i1="refund")
    records = emails_of(decide(seller, built.request_id, i2="refund"))
    assert records[1]["subject"].endswith("đã xử lý yêu cầu hoàn hàng của bạn")
    assert "Sản phẩm 1" not in records[1]["body_text"]


def test_one_changed_and_one_new_item_in_one_round_is_an_update(seller: Seller) -> None:
    built = two_lines(seller)
    decide(seller, built.request_id, i1="refund")
    records = emails_of(decide(seller, built.request_id, i1="reject", i2="refund"))
    assert "đã cập nhật quyết định" in records[1]["subject"]
    assert records[1]["item_ids"] == ["i1", "i2"]


def test_a_shop_name_with_line_breaks_and_control_characters_cannot_add_a_header(outbox: Outbox) -> None:
    from tests.seller_helpers import make_seller

    hostile = make_seller(shop_name="Gốm\r\nBcc: evil@example.com\x00\x07 Lan\u2028X-Evil: 1")
    built = two_lines(hostile)
    response = decide(hostile, built.request_id, i1="refund")
    assert emails_of(response)[0]["status"] == "sent"

    message = outbox.messages[0].parsed()
    assert message["Bcc"] is None and message["X-Evil"] is None
    allowed = {"from", "to", "reply-to", "subject", "date", "message-id", "content-type", "mime-version"}
    assert {name.lower() for name in message.keys()} <= allowed | {"content-transfer-encoding"}  # noqa: SIM118
    sender_line = str(message["From"])
    assert "\n" not in sender_line and "\r" not in sender_line
    assert sender_line.endswith(f"<{SENDER}>")
    assert "Gốm Bcc: evil@example.com Lan X-Evil: 1 qua Thật Không?" in " ".join(sender_line.split())
    head = outbox.messages[0].raw.split(b"\r\n\r\n", 1)[0]
    assert not any(line.lower().startswith((b"bcc:", b"x-evil:")) for line in head.split(b"\r\n"))
    assert str(message["Reply-To"]) == hostile.email
    assert "\n" not in str(message["Subject"])
    assert str(message["To"]) == "lan.pham@example.com"


def test_the_headers_are_encoded_for_a_name_that_is_not_ascii(seller: Seller, outbox: Outbox) -> None:
    built = two_lines(seller)
    decide(seller, built.request_id, i1="refund")
    raw = outbox.messages[0].raw
    head = raw.split(b"\r\n\r\n", 1)[0]
    assert head.isascii()  # RFC 2047 words, no raw UTF-8 in a header
    assert b"=?utf-8?" in head.lower()


# ------------------------------------------------------------------------------------- the pure functions


def test_amounts_are_written_the_vietnamese_way() -> None:
    assert decision_email.format_vnd(45_000) == "45.000 ₫"
    assert decision_email.format_vnd(950) == "950 ₫"
    assert decision_email.format_vnd(1_250_000) == "1.250.000 ₫"
    assert decision_email.format_vnd(0) == "0 ₫"


@pytest.mark.parametrize(
    ("address", "normal"),
    [
        ("Lan.Pham@Example.com", "lan.pham@example.com"),
        ("lan+shop@example.com", "lan@example.com"),
        ("X+1@Gmail.com", "x@gmail.com"),
        ("x.y@googlemail.com", "xy@gmail.com"),
        ("X.Y+tag@GMAIL.COM", "xy@gmail.com"),
        ("  a.b@example.com ", "a.b@example.com"),  # dots count outside Gmail
    ],
)
def test_recipient_addresses_are_normalized_the_way_the_limit_counts_them(address: str, normal: str) -> None:
    assert decision_email.normalize_recipient(address) == normal


def test_clean_shop_name_drops_controls_and_breaks_and_never_returns_empty() -> None:
    assert decision_email.clean_shop_name("A\r\nB\tC\x00D\u200bE") == "A B CDE"
    assert decision_email.clean_shop_name("\x00\r\n") == "Shop"


def test_compose_is_a_fixed_template_for_each_decision() -> None:
    lines = [
        decision_email.DecidedLine("Cốc", 1, 45_000, SellerDecision.refund),
        decision_email.DecidedLine("Bát", 2, 90_000, SellerDecision.refund),
        decision_email.DecidedLine("Đĩa", 1, 10_000, SellerDecision.reject),
    ]
    subject, body = decision_email.compose("Gốm", "https://x.example/s/abc", lines, updated=False)
    assert subject == "Gốm đã xử lý yêu cầu hoàn hàng của bạn"
    assert body.startswith("Chào bạn,\n\n")
    assert "Tổng tiền hoàn: 135.000 ₫." in body
    assert body.endswith("Email này được gửi tự động theo quyết định của shop Gốm.")
    assert SELLER_NOTE not in body


def test_the_stored_row_keeps_the_decision_when_the_email_is_off(
    seller: Seller, mail_on: MailSetup, outbox: Outbox
) -> None:
    mail_on.set(EMAIL_SENDING_ENABLED="false")
    built: Built = two_lines(seller)
    records = emails_of(decide(seller, built.request_id, i1="refund"))
    assert records[0]["status"] == "not_sent" and not outbox.connections
