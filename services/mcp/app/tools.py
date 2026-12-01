"""Tool logic. Thin wrappers over the HTTP API; no business rule lives here."""

from __future__ import annotations

import re
from typing import Any

from app.client import ApiClient, ToolError

SHOP_ID_RE = re.compile(r"^[a-hjkmnp-z2-9]{8}$")
ORDER_CODE_RE = re.compile(r"^[A-Z0-9_-]{3,32}$")


def normalize_order_code(raw: str) -> str:
    """Same normalization as the API: drop whitespace, upper-case."""
    code = "".join(raw.split()).upper()
    if not ORDER_CODE_RE.fullmatch(code):
        raise ToolError(
            "validation_failed", "Mã đơn phải có 3 đến 32 ký tự gồm chữ, số, dấu gạch ngang hoặc gạch dưới."
        )
    return code


def _shop_id(raw: str) -> str:
    shop_id = raw.strip().lower()
    if not SHOP_ID_RE.fullmatch(shop_id):
        raise ToolError("validation_failed", "Mã shop gồm 8 ký tự, ví dụ k7m4q2xa.")
    return shop_id


async def verify_claim(client: ApiClient, shop_id: str, order_code: str) -> dict[str, Any]:
    shop = _shop_id(shop_id)
    code = normalize_order_code(order_code)
    result = await client.buyer_post(f"/api/buyer/shops/{shop}/order-lookup", {"order_code": code})
    link = f"{client.base_url}/s/{shop}"
    items = [
        {
            "item_id": it["item_id"],
            "product_name": it["product_name"],
            "quantity": it["quantity"],
            "has_active_request": it["has_active_request"],
        }
        for it in result["items"]
    ]
    return {
        "order_code": result["order_code"],
        "request_link": link,
        "items": items,
        "instruction_vi": (
            f"Mời bạn mở {link}, nhập mã đơn {result['order_code']}, chọn món cần hoàn rồi mô tả lỗi. "
            "Sau đó chụp ảnh bằng camera trên điện thoại theo hướng dẫn. Người bán sẽ xem và quyết định."
        ),
    }


async def create_trial_order(client: ApiClient) -> dict[str, Any]:
    order = await client.seller_request("POST", "/api/seller/orders/trial")
    return {
        "order_code": order["order_code"],
        "order_value_vnd": order["order_value_vnd"],
        "items": [
            {
                "item_id": it["item_id"],
                "product_name": it["product_name"],
                "quantity": it["quantity"],
                "line_value_vnd": it["line_value_vnd"],
            }
            for it in order["items"]
        ],
    }


async def get_verdict(client: ApiClient, order_code: str) -> dict[str, Any]:
    code = normalize_order_code(order_code)
    listing = await client.seller_request("GET", "/api/seller/requests", params={"order_code": code})
    requests = listing["items"]
    if not requests:
        return {
            "order_code": code,
            "request": None,
            "message_vi": "Đơn này chưa có yêu cầu hoàn hàng nào.",
        }
    latest = requests[0]  # newest first when order_code is given
    detail = await client.seller_request("GET", f"/api/seller/requests/{latest['request_id']}")
    # Build from an allow-list: buyer name and email, and signed image URLs, are never copied.
    items = []
    for it in detail["items"]:
        verdict = it.get("verdict")
        decision = it.get("decision")
        items.append(
            {
                "item_id": it["item_id"],
                "product_name": it["product_name"],
                "status": detail["status"],
                "label": it["label"],
                "trust_score": it["trust_score"],
                "quantity": it["quantity"],
                "line_value_vnd": it["line_value_vnd"],
                "summary_vi": verdict["summary_vi"] if verdict else None,
                "reply_drafts": verdict["reply_drafts"] if verdict else None,
                "seller_decision": decision["decision"] if decision else None,
            }
        )
    return {
        "order_code": code,
        "request": {
            "request_id": detail["request_id"],
            "status": detail["status"],
            "label": detail["label"],
            "trust_score": detail["trust_score"],
            "items": items,
        },
        "note_vi": "AI chỉ gợi ý. Người bán quyết định hoàn hay từ chối.",
    }
