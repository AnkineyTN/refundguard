"""Reply drafts for the buyer, from fixed templates (docs/contracts/ai.md section 6)."""

from __future__ import annotations

from app.schemas.generated import ReplyDrafts

REFUND = (
    "Shop đã xem ảnh bạn chụp và đồng ý hoàn tiền cho {product_name} trong đơn {order_code}. Shop xin lỗi vì sự cố này."
)
REJECT = (
    "Shop đã xem ảnh bạn chụp nhưng chưa đủ căn cứ để hoàn tiền cho {product_name} trong đơn {order_code}. "
    "Bạn nhắn shop nếu cần trao đổi thêm."
)
REQUEST_MORE_EVIDENCE = (
    "Shop cần thêm ảnh của {product_name} để xử lý đơn {order_code}. "
    "Bạn mở lại link của shop và chụp thêm giúp shop nhé."
)


def _fill(template: str, item_label: str, order_code: str) -> str:
    # str.replace and not str.format: an item label may contain braces.
    return template.replace("{product_name}", item_label).replace("{order_code}", order_code)


def reply_drafts(item_label: str, order_code: str) -> ReplyDrafts:
    """Drafts name the unit by ``item_label`` (for example "Áo thun (đơn vị 2/3)")."""
    return ReplyDrafts(
        refund=_fill(REFUND, item_label, order_code),
        reject=_fill(REJECT, item_label, order_code),
        request_more_evidence=_fill(REQUEST_MORE_EVIDENCE, item_label, order_code),
    )
