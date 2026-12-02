"""app.gateway: the API Gateway payload v2 adapter (Request, Response, client IP, cookies, JSON bodies)."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest

from app.errors import HttpError
from app.gateway import (
    Request,
    Response,
    expired_cookie,
    parse_viewer_address,
    resolve_client_ip,
    session_cookie,
)
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import (
    ApiErrorDetails,
    ApiErrorResponse,
    BuyerRequestCreate,
    Health,
    OrderLookupRequest,
    ProductCreateRequest,
    ShopPublic,
)
from tests.contract_schema import assert_matches_schema
from tests.events import api_event

# ---------------------------------------------------------------------------------------- Request


def test_request_reads_the_v2_payload() -> None:
    event = api_event(
        "post",
        "/api/buyer/shops/k7m4q2xa/order-lookup",
        body={"order_code": "DH-1"},
        query={"label": "trusted"},
        cookies=["tk_buyer=abc.def", "theme=dark"],
        headers={"X-Custom": "v"},
        viewer_address="198.51.100.10:46532",
    )
    request = Request.from_event(event)
    assert request.method == "POST"
    assert request.path == "/api/buyer/shops/k7m4q2xa/order-lookup"
    assert request.query == {"label": "trusted"}
    assert request.cookies == {"tk_buyer": "abc.def", "theme": "dark"}
    assert request.header("x-custom") == "v"
    assert request.header("X-CUSTOM") == "v"
    assert request.header("content-type") == "application/json"
    assert request.client_ip == "198.51.100.10"
    assert request.path_params == {}


def test_request_tolerates_a_bare_event() -> None:
    request = Request.from_event({})
    assert (request.method, request.path) == ("", "/")
    assert request.headers == {} and request.query == {} and request.cookies == {}
    assert request.client_ip is None
    assert request.body_bytes() == b""


def test_header_names_are_lower_cased() -> None:
    event = {"headers": {"X-Origin-Verify": "v", "Content-Type": "application/json"}}
    request = Request.from_event(event)
    assert request.headers == {"x-origin-verify": "v", "content-type": "application/json"}


def test_cookies_come_from_the_cookies_list_and_the_cookie_header() -> None:
    event = api_event(
        "GET", "/api/seller/me", cookies=["tk_seller=aaa", 'quoted="b b"'], headers={"cookie": "x=1; y=2"}
    )
    request = Request.from_event(event)
    assert request.cookies == {"tk_seller": "aaa", "quoted": "b b", "x": "1", "y": "2"}


def test_cookie_edge_cases() -> None:
    event = api_event("GET", "/x", cookies=["a=1", "a=2", "novalue", "=nameless", "b=c=d", " e = f "])
    assert Request.from_event(event).cookies == {"a": "1", "b": "c=d", "e": "f"}


def test_cookies_list_wins_over_the_cookie_header() -> None:
    event = api_event("GET", "/x", cookies=["a=from-list"], headers={"cookie": "a=from-header"})
    assert Request.from_event(event).cookies == {"a": "from-list"}


def test_body_is_returned_as_bytes() -> None:
    assert Request.from_event(api_event("POST", "/x", body="héllo")).body_bytes() == "héllo".encode()


def test_base64_body_is_decoded() -> None:
    event = api_event("POST", "/x", body={"order_code": "Đ-1"}, base64_body=True)
    assert event["isBase64Encoded"] is True
    assert json.loads(Request.from_event(event).body_bytes()) == {"order_code": "Đ-1"}


def test_invalid_base64_is_a_400_and_only_when_the_body_is_read() -> None:
    event = api_event("POST", "/x", body="***not base64***")
    event["isBase64Encoded"] = True
    request = Request.from_event(event)  # building the request never fails
    with pytest.raises(HttpError) as caught:
        request.body_bytes()
    assert caught.value.status == 400
    assert caught.value.code == "validation_failed"


# ----------------------------------------------------------------------------------- client IP


@pytest.mark.parametrize(
    ("viewer", "expected"),
    [
        ("198.51.100.10:46532", "198.51.100.10"),
        ("198.51.100.10", "198.51.100.10"),
        ("  198.51.100.10:1  ", "198.51.100.10"),
        ("[2001:db8::1]:46532", "2001:db8::1"),
        ("[2001:db8::1]", "2001:db8::1"),
        ("[2001:DB8:0:0:0:0:0:1]:443", "2001:db8::1"),
        ("2001:db8::1", "2001:db8::1"),
        ("2001:db8::1:46532", "2001:db8::1"),  # a bare IPv6 address followed by a port
        # A short port is also a valid last IPv6 group; CloudFront always appends the port, so it is dropped.
        ("2001:db8::1:443", "2001:db8::1"),
        ("2001:db8::abcd:80", "2001:db8::abcd"),
        ("2001:db8::1:8080", "2001:db8::1"),
        ("2001:db8:0:0:0:0:0:1:5000", "2001:db8::1"),
        ("::1", "::1"),
    ],
)
def test_viewer_address_drops_the_port(viewer: str, expected: str) -> None:
    assert parse_viewer_address(viewer) == expected


@pytest.mark.parametrize(
    "viewer", ["", "   ", "garbage", "999.1.1.1:80", "[2001:db8::1", "[garbage]:80", "1.2.3.4:5:6"]
)
def test_unusable_viewer_address_is_none(viewer: str) -> None:
    assert parse_viewer_address(viewer) is None


def test_one_ipv6_client_on_many_ports_is_one_ip() -> None:
    """The lookup lock counts per IP: the source port must never split one client into many."""
    ports = ["80", "443", "8080", "46532", "65535"]
    assert {parse_viewer_address(f"2001:db8::1:{port}") for port in ports} == {"2001:db8::1"}
    assert {parse_viewer_address(f"[2001:db8::1]:{port}") for port in ports} == {"2001:db8::1"}


def test_resolve_client_ip_prefers_the_cloudfront_header() -> None:
    event = api_event("GET", "/x", viewer_address="198.51.100.10:46532", source_ip="203.0.113.9")
    assert resolve_client_ip(event) == "198.51.100.10"


def test_resolve_client_ip_handles_a_bracketed_ipv6_viewer() -> None:
    event = api_event("GET", "/x", viewer_address="[2001:db8:abcd::7]:51000", source_ip="203.0.113.9")
    assert resolve_client_ip(event) == "2001:db8:abcd::7"


def test_resolve_client_ip_falls_back_to_the_source_ip() -> None:
    assert resolve_client_ip(api_event("GET", "/x", source_ip="203.0.113.9")) == "203.0.113.9"


@pytest.mark.parametrize("viewer", ["", "garbage"])
def test_resolve_client_ip_falls_back_when_the_header_is_unusable(viewer: str) -> None:
    event = api_event("GET", "/x", viewer_address=viewer, source_ip="203.0.113.9")
    assert resolve_client_ip(event) == "203.0.113.9"


def test_resolve_client_ip_header_name_is_case_insensitive() -> None:
    event = {"headers": {"CloudFront-Viewer-Address": "198.51.100.10:80"}}
    assert resolve_client_ip(event) == "198.51.100.10"


def test_resolve_client_ip_is_none_without_any_source() -> None:
    assert resolve_client_ip({}) is None
    assert resolve_client_ip({"headers": {}, "requestContext": {"http": {}}}) is None


# --------------------------------------------------------------------------------------- Response


def test_json_response_uses_the_contract_wire_form() -> None:
    response = Response.json(ShopPublic(shop_id="k7m4q2xa", shop_name="Gốm Lan Bát Tràng"))
    lambda_response = response.to_lambda()
    assert set(lambda_response) == {"statusCode", "headers", "body"}  # no "cookies" when there are none
    assert lambda_response["statusCode"] == 200
    assert lambda_response["headers"] == {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
    assert json.loads(lambda_response["body"]) == {"shop_id": "k7m4q2xa", "shop_name": "Gốm Lan Bát Tràng"}
    assert "Gốm Lan Bát Tràng" in lambda_response["body"]  # UTF-8, not \u escapes


def test_json_response_omits_unset_optional_fields() -> None:
    assert Response.json(ApiErrorDetails()).body == "{}"
    assert json.loads(Response.json(ApiErrorDetails(retry_after_s=3)).body) == {"retry_after_s": 3}


def test_json_response_status_and_cookies() -> None:
    cookie = session_cookie("tk_seller", "v", path="/api/seller", max_age_s=60)
    response = Response.json(Health(status="ok", version="0.1.0"), status=201, cookies=[cookie])
    lambda_response = response.to_lambda()
    assert lambda_response["statusCode"] == 201
    assert lambda_response["cookies"] == [cookie]


def test_no_content_response() -> None:
    lambda_response = Response.no_content().to_lambda()
    assert lambda_response == {"statusCode": 204, "headers": {"Cache-Control": "no-store"}, "body": ""}
    cleared = Response.no_content(cookies=[expired_cookie("tk_seller", path="/api/seller")]).to_lambda()
    assert cleared["statusCode"] == 204 and len(cleared["cookies"]) == 1


def test_extra_headers_are_kept() -> None:
    response = Response.json(Health(status="ok", version="1"), headers={"Cache-Control": "no-store"})
    assert response.to_lambda()["headers"] == {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
    }


def test_error_response_is_the_api_error_envelope() -> None:
    error = HttpError(429, "lookup_locked", "Bạn đã nhập sai mã đơn quá nhiều lần.", {"retry_after_s": 540})
    lambda_response = Response.from_error(error).to_lambda()
    assert lambda_response["statusCode"] == 429
    assert lambda_response["headers"]["Content-Type"] == "application/json; charset=utf-8"
    body = json.loads(lambda_response["body"])
    assert body == {
        "error": {
            "code": "lookup_locked",
            "message_vi": "Bạn đã nhập sai mã đơn quá nhiều lần.",
            "details": {"retry_after_s": 540},
        }
    }
    assert_matches_schema("api_error_response", body)
    assert ApiErrorResponse.model_validate(body).error.code == "lookup_locked"


# ---------------------------------------------------------------------------------------- cookies


def test_session_cookie_has_the_attributes_of_api_md() -> None:
    assert (
        session_cookie("tk_seller", "payload.sig", path="/api/seller", max_age_s=604800)
        == "tk_seller=payload.sig; Max-Age=604800; Path=/api/seller; HttpOnly; Secure; SameSite=Lax"
    )


def test_expired_cookie_clears_the_cookie_on_the_same_path() -> None:
    cookie = expired_cookie("tk_buyer", path="/api/buyer")
    assert cookie.startswith("tk_buyer=;")
    attributes = {part.strip().split("=")[0] for part in cookie.split(";")}
    assert {"Max-Age", "Expires", "Path", "HttpOnly", "Secure", "SameSite"} <= attributes
    assert "Max-Age=0" in cookie and "Path=/api/buyer" in cookie


@pytest.mark.parametrize(
    ("name", "value", "path", "max_age"),
    [
        ("", "v", "/api", 1),
        ("a b", "v", "/api", 1),
        ("a;b", "v", "/api", 1),
        ("a=b", "v", "/api", 1),
        ("n", "a;b", "/api", 1),
        ("n", "a b", "/api", 1),
        ("n", "a,b", "/api", 1),
        ("n", '"q"', "/api", 1),
        ("n", "line\nbreak", "/api", 1),
        ("n", "v", "api", 1),
        ("n", "v", "/api;Domain=evil.example", 1),
        ("n", "v", "/api", -1),
    ],
)
def test_session_cookie_rejects_unsafe_input(name: str, value: str, path: str, max_age: int) -> None:
    with pytest.raises(ValueError):
        session_cookie(name, value, path=path, max_age_s=max_age)


# ------------------------------------------------------------------------------------ JSON bodies


def _request(body: str, content_type: str | None = "application/json") -> Request:
    headers = {"content-type": content_type} if content_type else {}
    return Request(method="POST", path="/x", headers=headers, raw_body=body)


def _fields(error: HttpError) -> dict[str, str]:
    assert error.details.fields is not None
    return {item.field: item.message_vi for item in error.details.fields}


def _parse_error(request: Request, model: type[Any]) -> HttpError:
    with pytest.raises(HttpError) as caught:
        request.parse_body(model)
    error = caught.value
    assert (error.status, error.code) == (400, "validation_failed")
    assert_matches_schema("api_error_response", to_contract_json(error.response_model))
    return error


def test_parse_body_returns_the_validated_model() -> None:
    model = _request('{"order_code": "DH-7K2Q9M"}').parse_body(OrderLookupRequest)
    assert model == OrderLookupRequest(order_code="DH-7K2Q9M")


@pytest.mark.parametrize("content_type", ["application/json", "application/json; charset=utf-8", "Application/JSON"])
def test_parse_body_accepts_json_content_types(content_type: str) -> None:
    assert _request('{"order_code": "A"}', content_type).parse_body(OrderLookupRequest).order_code == "A"


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded", "application/jsonx"])
def test_parse_body_only_accepts_json(content_type: str | None) -> None:
    _parse_error(_request('{"order_code": "A"}', content_type), OrderLookupRequest)


def test_parse_body_rejects_an_empty_body() -> None:
    _parse_error(_request(""), OrderLookupRequest)


@pytest.mark.parametrize("body", ["not json", "{", "[]", "null", "5"])
def test_parse_body_rejects_what_is_not_a_json_object(body: str) -> None:
    error = _parse_error(_request(body), OrderLookupRequest)
    assert set(_fields(error)) == {"body"}


def test_parse_body_rejects_bytes_that_are_not_utf8() -> None:
    event = api_event("POST", "/x", headers={"content-type": "application/json"})
    event["body"] = base64.b64encode(b'{"order_code": "\xff\xfe"}').decode("ascii")
    event["isBase64Encoded"] = True
    _parse_error(Request.from_event(event), OrderLookupRequest)


def test_parse_body_names_the_failing_fields() -> None:
    error = _parse_error(_request("{}"), OrderLookupRequest)
    assert list(_fields(error)) == ["order_code"]


def test_parse_body_is_strict_about_types() -> None:
    _parse_error(_request('{"order_code": 5}'), OrderLookupRequest)
    _parse_error(_request('{"order_code": ""}'), OrderLookupRequest)
    _parse_error(_request('{"order_code": "' + "a" * 41 + '"}'), OrderLookupRequest)


def test_parse_body_rejects_unknown_fields() -> None:
    error = _parse_error(_request('{"order_code": "A", "is_admin": true}'), OrderLookupRequest)
    assert list(_fields(error)) == ["is_admin"]


def test_parse_body_reports_nested_paths() -> None:
    body = '{"name": "Bình", "price_vnd": 950000, "image_ids": ["not-a-ulid"]}'
    error = _parse_error(_request(body), ProductCreateRequest)
    assert list(_fields(error)) == ["image_ids.0"]


def test_parse_body_never_echoes_what_the_buyer_typed() -> None:
    body = json.dumps(
        {
            "order_code": "DH-7K2Q9M",
            "buyer_name": "Trần Văn Minh",
            "buyer_email": "minh.tran@private-example",
            "consent": True,
            "items": [{"item_id": "i1", "complaint_text": "ok"}],
        },
        ensure_ascii=False,
    )
    error = _parse_error(_request(body), BuyerRequestCreate)
    assert set(_fields(error)) == {"buyer_email", "items.0.complaint_text"}
    wire = Response.from_error(error).body
    for secret in ("minh.tran@private-example", "Trần Văn Minh", "DH-7K2Q9M"):
        assert secret not in wire


def test_parse_body_caps_the_number_of_field_errors() -> None:
    body = json.dumps({f"extra_{i}": i for i in range(60)})
    error = _parse_error(_request(body), OrderLookupRequest)
    assert error.details.fields is not None
    assert len(error.details.fields) == 20


def test_field_messages_fit_the_contract() -> None:
    error = _parse_error(_request('{"order_code": 5, "x": 1}'), OrderLookupRequest)
    assert error.details.fields is not None
    for item in error.details.fields:
        assert 1 <= len(item.field) <= 100
        assert 1 <= len(item.message_vi) <= 200
