"""MCP server (stdio). Run: uv run --directory services/mcp python -m app.server"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools
from app.client import ApiClient, Settings, ToolError

mcp = FastMCP("thatkhong")

_cache: dict[tuple[str, str, str], ApiClient] = {}


def _client(*, need_seller: bool) -> ApiClient:
    """One client per configuration, so the seller cookie survives between tool calls."""
    settings = Settings.from_env(os.environ, need_seller=need_seller)
    key = (settings.base_url, settings.seller_phone, settings.seller_password)
    if key not in _cache:
        _cache[key] = ApiClient(settings)
    return _cache[key]


async def _run(need_seller: bool, call: Callable[[ApiClient], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    try:
        return await call(_client(need_seller=need_seller))
    except ToolError as err:
        return err.to_result()


@mcp.tool(
    description=(
        "Kiểm tra mã đơn của khách trước khi hướng dẫn họ gửi yêu cầu hoàn hàng. "
        "Trả về link gửi yêu cầu của shop, các món trong đơn (tên, số lượng, đã có yêu cầu hay chưa) "
        "và một câu hướng dẫn cho người mua. Mã sai trả order_not_found; bị khóa tạm trả lookup_locked "
        "kèm retry_after_s. Công cụ này không gọi AI và không đưa ra kết luận nào."
    )
)
async def verify_claim(shop_id: str, order_code: str) -> dict[str, Any]:
    return await _run(False, lambda c: tools.verify_claim(c, shop_id, order_code))


@mcp.tool(
    description=(
        "Dành cho người bán (cấu hình qua biến môi trường): tạo một đơn dùng thử và trả về mã đơn cùng "
        "các món, để có ngay một mã đơn thử luồng hoàn hàng."
    )
)
async def create_trial_order() -> dict[str, Any]:
    return await _run(True, tools.create_trial_order)


@mcp.tool(
    description=(
        "Dành cho người bán: lấy kết luận của yêu cầu hoàn hàng mới nhất của một đơn. Trả về theo từng món: "
        "trạng thái, nhãn, điểm, số lượng, giá trị dòng, tóm tắt và các tin nhắn trả lời soạn sẵn. "
        "AI chỉ gợi ý, người bán quyết định hoàn hay từ chối; không tự hoàn tiền dựa trên kết quả này. "
        "Không trả họ tên, email người mua hay link ảnh."
    )
)
async def get_verdict(order_code: str) -> dict[str, Any]:
    return await _run(True, lambda c: tools.get_verdict(c, order_code))


if __name__ == "__main__":
    mcp.run()
