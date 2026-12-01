from __future__ import annotations

import json
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from app import server


def _payload(result: Any) -> dict[str, Any]:
    data = json.loads(result.content[0].text)
    assert isinstance(data, dict)
    return data


async def test_lists_exactly_three_tools_with_input_schemas() -> None:
    async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
        listed = await session.list_tools()

    tools = {t.name: t for t in listed.tools}
    assert set(tools) == {"verify_claim", "create_trial_order", "get_verdict"}
    assert tools["verify_claim"].inputSchema["required"] == ["shop_id", "order_code"]
    assert tools["get_verdict"].inputSchema["required"] == ["order_code"]
    assert tools["create_trial_order"].inputSchema["type"] == "object"
    for t in tools.values():
        assert t.description
    assert "người bán quyết định" in (tools["get_verdict"].description or "")


async def test_missing_env_returns_error_instead_of_crashing(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("TK_BASE_URL", "TK_SELLER_PHONE", "TK_SELLER_PASSWORD"):
        monkeypatch.delenv(name, raising=False)

    async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
        buyer = await session.call_tool("verify_claim", {"shop_id": "k7m4q2xa", "order_code": "DH-3C6V8B"})
        seller = await session.call_tool("get_verdict", {"order_code": "DH-3C6V8B"})
        # The server is still alive after both errors.
        listed = await session.list_tools()

    assert _payload(buyer)["error"] == "missing_config"
    assert "TK_BASE_URL" in _payload(buyer)["message_vi"]
    assert _payload(seller)["error"] == "missing_config"
    assert "TK_SELLER_PHONE" in _payload(seller)["message_vi"]
    assert len(listed.tools) == 3


async def test_seller_tool_needs_seller_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TK_BASE_URL", "https://example.cloudfront.net")
    monkeypatch.delenv("TK_SELLER_PHONE", raising=False)
    monkeypatch.delenv("TK_SELLER_PASSWORD", raising=False)

    async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
        res = await session.call_tool("create_trial_order", {})

    out = _payload(res)
    assert out["error"] == "missing_config"
    assert "TK_SELLER_PASSWORD" in out["message_vi"]
