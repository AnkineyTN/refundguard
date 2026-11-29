"""app.main: the Lambda entry point (routing, 404, error envelope, logs without personal data)."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.errors import HttpError
from app.gateway import Request, Response, session_cookie
from app.main import create_handler, handler
from app.router import Router
from app.schemas.generated import Health
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body

LOGGER = "app.main"
PHONE = "0912345678"
NAME = "Nguyễn Văn Thử"


class FakeContext:
    aws_request_id = "11111111-2222-3333-4444-555555555555"


def build(router: Router) -> Any:
    return create_handler(router)


def test_module_handler_serves_health() -> None:
    response = handler(api_event("GET", "/api/health"), None)
    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/json; charset=utf-8"


def test_response_has_the_lambda_proxy_shape() -> None:
    router = Router()
    router.add("GET", "/api/ok", lambda _r: Response.json(Health(status="ok", version="9")))
    response = build(router)(api_event("GET", "/api/ok"), None)
    assert set(response) == {"statusCode", "headers", "body"}
    assert isinstance(response["body"], str)


def test_the_result_is_plain_json_as_lambda_requires() -> None:
    cookie = session_cookie("tk_seller", "v", path="/api/seller", max_age_s=60)
    router = Router()
    router.add("GET", "/api/ok", lambda _r: Response.json(Health(status="ok", version="9"), cookies=[cookie]))
    for response in (
        build(router)(api_event("GET", "/api/ok"), None),
        build(router)(api_event("GET", "/api/missing"), None),
        handler(api_event("GET", "/api/health"), None),
    ):
        assert json.loads(json.dumps(response)) == response


def test_cookies_are_passed_to_api_gateway() -> None:
    cookie = session_cookie("tk_seller", "v", path="/api/seller", max_age_s=60)
    router = Router()
    router.add("GET", "/api/ok", lambda _r: Response.no_content(cookies=[cookie]))
    response = build(router)(api_event("GET", "/api/ok"), None)
    assert response["cookies"] == [cookie]


def test_path_parameters_reach_the_handler() -> None:
    seen: dict[str, str] = {}

    def show(request: Request) -> Response:
        seen.update(request.path_params)
        return Response.no_content()

    router = Router()
    router.add("GET", "/api/things/{thing_id}/parts/{part}", show)
    build(router)(api_event("GET", "/api/things/t1/parts/p%2D2"), None)
    assert seen == {"thing_id": "t1", "part": "p-2"}


def test_unknown_path_is_404_not_found() -> None:
    response = handler(api_event("GET", "/api/no/such/thing"), None)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"
    assert_matches_schema("api_error_response", json_body(response))
    assert response["headers"]["Content-Type"] == "application/json; charset=utf-8"


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
def test_wrong_method_is_404_not_found(method: str) -> None:
    response = handler(api_event(method, "/api/health"), None)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"


@pytest.mark.parametrize("path", ["/", "/api", "/api/", "/api/health/", "/health", "/API/health"])
def test_near_miss_paths_are_404(path: str) -> None:
    assert handler(api_event("GET", path), None)["statusCode"] == 404


def test_http_error_from_a_route_becomes_its_response() -> None:
    def locked(_request: Request) -> Response:
        raise HttpError(429, "lookup_locked", "Bạn đã nhập sai quá nhiều lần.", {"retry_after_s": 540})

    router = Router()
    router.add("GET", "/api/locked", locked)
    response = build(router)(api_event("GET", "/api/locked"), None)
    assert response["statusCode"] == 429
    assert json_body(response)["error"]["details"] == {"retry_after_s": 540}
    assert_matches_schema("api_error_response", json_body(response))


def test_unexpected_exception_is_500_internal_error() -> None:
    def boom(_request: Request) -> Response:
        raise RuntimeError(f"cannot find buyer {NAME} {PHONE}")

    router = Router()
    router.add("POST", "/api/boom", boom)
    response = build(router)(api_event("POST", "/api/boom", body={"buyer_phone": PHONE}), None)
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert_matches_schema("api_error_response", json_body(response))
    assert PHONE not in response["body"] and NAME not in response["body"] and "RuntimeError" not in response["body"]


def test_unexpected_exception_log_has_no_personal_data(caplog: pytest.LogCaptureFixture) -> None:
    def boom(_request: Request) -> Response:
        raise ValueError(f"cannot find buyer {NAME} {PHONE}")

    router = Router()
    router.add("POST", "/api/buyers/{buyer_ref}/boom", boom)
    event = api_event(
        "POST",
        f"/api/buyers/{PHONE}/boom",
        body={"buyer_phone": PHONE, "buyer_name": NAME},
        headers={"x-custom": NAME},
        cookies=["tk_buyer=session-secret-value"],
        query={"name": NAME},
        viewer_address="198.51.100.10:46532",
    )
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        response = build(router)(event, FakeContext())
    assert response["statusCode"] == 500

    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1
    entry = json.loads(errors[0].getMessage())
    assert entry["event"] == "unhandled_error"
    assert entry["exc_type"] == "ValueError"
    assert entry["method"] == "POST"
    assert entry["route"] == "/api/buyers/{buyer_ref}/boom"  # the template, never the concrete path
    assert entry["aws_request_id"] == FakeContext.aws_request_id
    assert any(frame.endswith(":boom") for frame in entry["frames"])  # where it happened: file:line:function only

    everything = caplog.text + json.dumps(entry, ensure_ascii=False)
    for private in (PHONE, NAME, "session-secret-value", "198.51.100.10", "cannot find buyer"):
        assert private not in everything


def test_log_keeps_the_aws_error_code_but_not_its_message(caplog: pytest.LogCaptureFixture) -> None:
    def denied(_request: Request) -> Response:
        raise ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": f"user {NAME} may not read {PHONE}"}},
            "GetItem",
        )

    router = Router()
    router.add("GET", "/api/denied", denied)
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        response = build(router)(api_event("GET", "/api/denied"), None)
    assert response["statusCode"] == 500
    entry = json.loads(caplog.records[-1].getMessage())
    assert entry["exc_type"] == "ClientError"
    assert entry["aws_error_code"] == "AccessDeniedException"
    assert PHONE not in caplog.text and NAME not in caplog.text


def test_a_config_error_is_a_500_that_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("AI_RUNTIME", "bedrock")
    with caplog.at_level(logging.ERROR, logger=LOGGER):
        response = handler(api_event("GET", "/api/health"), None)
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    entry = json.loads(caplog.records[-1].getMessage())
    assert entry["exc_type"] == "ConfigError"
    assert "AI_RUNTIME" in entry["detail"]
    assert "bedrock" not in caplog.text


def test_server_side_http_errors_are_logged_by_code(caplog: pytest.LogCaptureFixture) -> None:
    def down(_request: Request) -> Response:
        raise HttpError(502, "ai_unavailable", f"Không gọi được AI cho {NAME}.")

    router = Router()
    router.add("POST", "/api/down", down)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        response = build(router)(api_event("POST", "/api/down"), None)
    assert response["statusCode"] == 502
    entry = json.loads(caplog.records[-1].getMessage())
    assert (entry["event"], entry["status"], entry["code"], entry["route"]) == (
        "http_error",
        502,
        "ai_unavailable",
        "/api/down",
    )
    assert NAME not in caplog.text


def test_client_errors_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        handler(api_event("GET", "/api/missing"), None)
    assert caplog.records == []


def test_a_route_must_return_a_response() -> None:
    def bad(_request: Request) -> Any:
        return {"statusCode": 200}

    router = Router()
    router.add("GET", "/api/bad", bad)
    response = build(router)(api_event("GET", "/api/bad"), None)
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"


@pytest.mark.parametrize("event", [None, [], "text", 5])
def test_handler_never_raises_on_a_malformed_event(event: Any) -> None:
    response = handler(event, None)
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
