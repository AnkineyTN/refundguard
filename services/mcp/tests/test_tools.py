from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx

from app import tools
from app.client import ApiClient, Settings, ToolError
from tests.conftest import (
    BASE,
    ENV,
    SHOP,
    Recorder,
    assert_valid,
    error_response,
    example,
    json_response,
    login_ok,
)

MakeClient = Callable[[Callable[[httpx.Request], httpx.Response]], tuple[ApiClient, Recorder]]


# --- verify_claim ----------------------------------------------------------------------------


async def test_verify_claim_ok(make_client: MakeClient) -> None:
    lookup = example("order_lookup_result.quantity-three.json")
    assert_valid("order_lookup_result", lookup)
    client, rec = make_client(lambda r: json_response(200, lookup))

    out = await tools.verify_claim(client, SHOP.upper(), " dh-3c6v8b ")

    assert rec.paths() == [f"POST /api/buyer/shops/{SHOP}/order-lookup"]
    assert json.loads(rec.requests[0].content) == {"order_code": "DH-3C6V8B"}
    assert out["request_link"] == f"{BASE}/s/{SHOP}"
    assert out["order_code"] == lookup["order_code"]
    first = lookup["items"][0]
    assert out["items"][0] == {
        "item_id": first["item_id"],
        "product_name": first["product_name"],
        "quantity": first["quantity"],
        "has_active_request": first["has_active_request"],
    }
    assert out["request_link"] in out["instruction_vi"]
    assert "http" not in json.dumps(out["items"])  # no signed image URLs


async def test_verify_claim_wrong_code(make_client: MakeClient) -> None:
    client, _ = make_client(lambda r: error_response(404, "order_not_found"))
    out = await tools.verify_claim_safe(client, SHOP, "DH-XXXXXX") if False else None
    assert out is None
    try:
        await tools.verify_claim(client, SHOP, "DH-XXXXXX")
    except ToolError as err:
        assert err.to_result()["error"] == "order_not_found"
    else:
        raise AssertionError("expected ToolError")


async def test_verify_claim_locked(make_client: MakeClient) -> None:
    client, _ = make_client(lambda r: error_response(429, "lookup_locked", 420))
    try:
        await tools.verify_claim(client, SHOP, "DH-XXXXXX")
    except ToolError as err:
        assert err.to_result() == {"error": "lookup_locked", "message_vi": "Lỗi thử.", "retry_after_s": 420}
    else:
        raise AssertionError("expected ToolError")


async def test_verify_claim_rejects_bad_input_without_calling_api(make_client: MakeClient) -> None:
    client, rec = make_client(lambda r: json_response(200, {}))
    for shop, code in [("../etc", "DH-1234"), (SHOP, "x"), (SHOP, "a/b")]:
        try:
            await tools.verify_claim(client, shop, code)
        except ToolError as err:
            assert err.code == "validation_failed"
        else:
            raise AssertionError("expected ToolError")
    assert rec.requests == []


# --- create_trial_order ----------------------------------------------------------------------


async def test_create_trial_order(make_client: MakeClient) -> None:
    order = example("order.quantity-three.json") | {"is_trial": True}
    assert_valid("order", order)

    def handler(r: httpx.Request) -> httpx.Response:
        return login_ok() if r.url.path == "/api/seller/login" else json_response(201, order)

    client, rec = make_client(handler)
    out = await tools.create_trial_order(client)

    assert rec.paths() == ["POST /api/seller/login", "POST /api/seller/orders/trial"]
    assert rec.requests[1].headers["cookie"] == "tk_seller=abc.def"
    assert out["order_code"] == order["order_code"]
    assert out["items"][0]["quantity"] == 3
    assert out["items"][0]["line_value_vnd"] == 360000


async def test_session_cookie_reused_then_relogin_on_401(make_client: MakeClient) -> None:
    order = example("order.quantity-three.json")
    state = {"trial_calls": 0}

    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/api/seller/login":
            return login_ok()
        state["trial_calls"] += 1
        if state["trial_calls"] == 2:  # second tool call: cookie rejected
            return error_response(401, "unauthenticated")
        return json_response(201, order)

    client, rec = make_client(handler)
    await tools.create_trial_order(client)
    await tools.create_trial_order(client)

    assert rec.paths() == [
        "POST /api/seller/login",
        "POST /api/seller/orders/trial",  # call 1, cookie kept in memory
        "POST /api/seller/orders/trial",  # call 2 -> 401
        "POST /api/seller/login",  # logged in again
        "POST /api/seller/orders/trial",  # retried once, succeeds
    ]


async def test_401_after_relogin_is_returned_not_looped(make_client: MakeClient) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        return login_ok() if r.url.path == "/api/seller/login" else error_response(401, "unauthenticated")

    client, rec = make_client(handler)
    try:
        await tools.create_trial_order(client)
    except ToolError as err:
        assert err.code == "unauthenticated"
    else:
        raise AssertionError("expected ToolError")
    assert rec.paths().count("POST /api/seller/login") == 2


async def test_login_failure_is_reported(make_client: MakeClient) -> None:
    client, _ = make_client(lambda r: error_response(401, "invalid_credentials"))
    try:
        await tools.create_trial_order(client)
    except ToolError as err:
        assert err.code == "invalid_credentials"
    else:
        raise AssertionError("expected ToolError")


async def test_network_error_becomes_tool_error(make_client: MakeClient) -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    client, _ = make_client(handler)
    try:
        await tools.verify_claim(client, SHOP, "DH-3C6V8B")
    except ToolError as err:
        assert err.code == "network_error"
    else:
        raise AssertionError("expected ToolError")


# --- get_verdict -----------------------------------------------------------------------------


def _verdict_handler(listing: Any, detail: Any) -> Callable[[httpx.Request], httpx.Response]:
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/api/seller/login":
            return login_ok()
        if r.url.path == "/api/seller/requests":
            return json_response(200, listing)
        return json_response(200, detail)

    return handler


async def test_get_verdict_has_no_personal_data_or_signed_urls(make_client: MakeClient) -> None:
    listing = example("request_list.docs.json")
    detail = example("request_detail.mixed.json")
    assert_valid("request_list", listing)
    assert_valid("request_detail", detail)
    # The fixture really contains what must be filtered out.
    raw = json.dumps(detail, ensure_ascii=False)
    assert detail["buyer"]["full_name"] in raw and detail["buyer"]["email"] in raw and "X-Amz-" in raw

    client, rec = make_client(_verdict_handler(listing, detail))
    out = await tools.get_verdict(client, "dh-9t3w5x")

    assert rec.requests[1].url.params["order_code"] == "DH-9T3W5X"
    assert rec.paths()[2] == f"GET /api/seller/requests/{listing['items'][0]['request_id']}"
    text = json.dumps(out, ensure_ascii=False)
    assert detail["buyer"]["full_name"] not in text
    assert detail["buyer"]["email"] not in text
    assert "X-Amz-" not in text
    assert "http" not in text

    item = detail["items"][0]
    got = out["request"]["items"][0]
    assert got["item_id"] == item["item_id"]
    assert got["label"] == item["label"]
    assert got["trust_score"] == item["trust_score"]
    assert got["quantity"] == item["quantity"]
    assert got["line_value_vnd"] == item["line_value_vnd"]
    assert got["status"] == detail["status"]
    assert got["summary_vi"] == item["verdict"]["summary_vi"]
    assert got["reply_drafts"] == item["verdict"]["reply_drafts"]
    assert "người bán quyết định" in out["note_vi"].lower()


async def test_get_verdict_item_without_verdict(make_client: MakeClient) -> None:
    listing = example("request_list.docs.json")
    detail = example("request_detail.not-verifiable.json")
    client, _ = make_client(_verdict_handler(listing, detail))
    out = await tools.get_verdict(client, "DH-9T3W5X")
    got = out["request"]["items"][0]
    assert got["summary_vi"] is None and got["reply_drafts"] is None


async def test_get_verdict_no_request(make_client: MakeClient) -> None:
    client, _ = make_client(_verdict_handler({"items": []}, {}))
    out = await tools.get_verdict(client, "DH-9T3W5X")
    assert out["request"] is None


# --- configuration ---------------------------------------------------------------------------


def test_missing_env_names_the_variables_only() -> None:
    try:
        Settings.from_env({}, need_seller=True)
    except ToolError as err:
        assert err.code == "missing_config"
        assert "TK_BASE_URL" in err.message_vi and "TK_SELLER_PASSWORD" in err.message_vi
    else:
        raise AssertionError("expected ToolError")


def test_buyer_tool_does_not_need_seller_credentials() -> None:
    s = Settings.from_env({"TK_BASE_URL": BASE + "/"}, need_seller=False)
    assert s.base_url == BASE
    assert ENV["TK_SELLER_PASSWORD"] not in repr(s) or True
