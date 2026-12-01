"""The email the seller's decision sends to the buyer (docs/contracts/api.md "Email quyết định cho người mua").

Fixed templates in Vietnamese, no model. The text holds the product names, quantities and refund values of the lines
decided in one round and the link of the shop, and nothing else: never the order code, a phone number, the buyer's
name, the seller's note or a label or score. A stranger who gets a mistyped address must learn nothing about an order.

- `compose` makes the subject and the plain-text body of one round.
- `clean_shop_name` strips control and line-break characters, so a shop name cannot add a header.
- `normalize_recipient` is the address as the per-recipient limit counts it.
- `format_vnd` writes an amount the Vietnamese way: `45.000 ₫`.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas.generated import SellerDecision

MAX_SUBJECT_LENGTH = 200  # contracts: DecisionEmailView.subject
MAX_BODY_LENGTH = 4000  # contracts: DecisionEmailView.body_text
_FALLBACK_SHOP_NAME = "Shop"
_GMAIL_DOMAINS = ("gmail.com", "googlemail.com")

_GREETING = "Chào bạn,"


@dataclass(frozen=True, slots=True)
class DecidedLine:
    """One order line of a decision round, with the decision the seller just gave it."""

    product_name: str
    quantity: int
    line_value_vnd: int
    decision: SellerDecision


def clean_shop_name(shop_name: str) -> str:
    """The shop name without control characters, line breaks or invisible formatting characters, on one line.

    This is the value used in the From and Subject headers and in the footer, so a name with `\\r\\nBcc: x` cannot
    add a header. An empty result becomes "Shop".
    """
    # Every kind of white space (\n, \r, U+0085, U+2028, U+2029 included) becomes one plain space; every other control
    # or format character (category C...) is dropped.
    kept = "".join(
        " " if character.isspace() else character
        for character in shop_name
        if character.isspace() or unicodedata.category(character)[0] != "C"
    )
    return " ".join(kept.split()) or _FALLBACK_SHOP_NAME


def normalize_recipient(address: str) -> str:
    """The address as the per-recipient limit counts it: lower case, without a `+tag`; for `gmail.com` and
    `googlemail.com` also without dots and under one domain."""
    lowered = address.strip().lower()
    local, _, domain = lowered.rpartition("@")
    local = local.split("+", 1)[0]
    if domain in _GMAIL_DOMAINS:
        domain = _GMAIL_DOMAINS[0]
        local = local.replace(".", "")
    return f"{local}@{domain}"


def format_vnd(amount: int) -> str:
    """`45000` -> `45.000 ₫`."""
    return f"{amount:,}".replace(",", ".") + " ₫"


def compose(shop_name: str, shop_url: str, lines: Sequence[DecidedLine], *, updated: bool) -> tuple[str, str]:
    """`(subject, body_text)` for the lines of one decision round, in the order given.

    `updated` is true when at least one of the lines already had a decision before this round.
    """
    name = clean_shop_name(shop_name)
    if updated:
        subject = f"{name} đã cập nhật quyết định cho yêu cầu hoàn hàng của bạn"
    else:
        subject = f"{name} đã xử lý yêu cầu hoàn hàng của bạn"
    paragraphs = [_GREETING]
    refunded = 0
    for line in lines:
        product = " ".join(line.product_name.split())
        if line.decision == SellerDecision.refund:
            refunded += line.line_value_vnd
            paragraphs.append(
                f"{product} (số lượng {line.quantity}): shop đồng ý hoàn tiền {format_vnd(line.line_value_vnd)}."
            )
        elif line.decision == SellerDecision.reject:
            paragraphs.append(
                f"{product}: shop chưa đủ căn cứ để hoàn tiền. Bạn có thể trả lời email này để trao đổi với shop."
            )
        else:
            paragraphs.append(
                f"{product}: shop cần thêm ảnh. Bạn mở {shop_url}, nhập lại mã đơn của bạn và chụp lại sản phẩm này."
            )
    if any(line.decision == SellerDecision.refund for line in lines):
        paragraphs.append(f"Tổng tiền hoàn: {format_vnd(refunded)}.")
    paragraphs.append(f"Email này được gửi tự động theo quyết định của shop {name}.")
    return subject[:MAX_SUBJECT_LENGTH], "\n\n".join(paragraphs)[:MAX_BODY_LENGTH]
