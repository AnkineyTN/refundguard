"""F2b: every API answer carries `Cache-Control: no-store`.

WebKit keeps a `410 Gone` without cache headers for 365 days, so Safari replayed the `410 session_expired` of (21) to
every capture page. The header is set once, where the handler builds the dict for API Gateway.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.gateway import Request, Response
from app.main import create_handler
from app.router import Router
from tests.capture.helpers import buyer_call, cookie_of, make_shop, start, submit
from tests.capture.test_resend_after_reopen import reopen
from tests.events import api_event, error_code

pytestmark = pytest.mark.usefixtures("_moto")

NO_STORE = "no-store"


def cache_control(response: dict[str, Any]) -> str | None:
    values = [v for k, v in response["headers"].items() if k.lower() == "cache-control"]
    assert len(values) <= 1
    return str(values[0]) if values else None


def test_session_without_a_cookie_is_401_no_store() -> None:
    response = buyer_call("GET", "/api/buyer/session")
    assert response["statusCode"] == 401
    assert cache_control(response) == NO_STORE


def test_session_of_a_reopened_request_is_410_no_store() -> None:
    old = start(make_shop())
    reopen(old)
    response = buyer_call("GET", "/api/buyer/session", cookie=old.cookie)
    assert response["statusCode"] == 410 and error_code(response) == "session_expired"
    assert cache_control(response) == NO_STORE


def test_submitting_a_request_is_201_with_cookie_and_no_store() -> None:
    response = submit(make_shop())
    assert response["statusCode"] == 201
    assert cookie_of(response)
    assert cache_control(response) == NO_STORE


def test_a_session_that_works_is_200_no_store() -> None:
    started = start(make_shop())
    response = buyer_call("GET", "/api/buyer/session", cookie=started.cookie)
    assert response["statusCode"] == 200
    assert cache_control(response) == NO_STORE


def test_a_204_is_no_store() -> None:
    router = Router()
    router.add("DELETE", "/api/nothing", lambda _r: Response.no_content())
    response = create_handler(router)(api_event("DELETE", "/api/nothing"), None)
    assert response["statusCode"] == 204
    assert cache_control(response) == NO_STORE


def test_unknown_route_and_unexpected_error_are_no_store() -> None:
    def boom(_request: Request) -> Response:
        raise RuntimeError("boom")

    router = Router()
    router.add("GET", "/api/boom", boom)
    handler = create_handler(router)
    missing = handler(api_event("GET", "/api/missing"), None)
    broken = handler(api_event("GET", "/api/boom"), None)
    assert (missing["statusCode"], broken["statusCode"]) == (404, 500)
    assert cache_control(missing) == NO_STORE
    assert cache_control(broken) == NO_STORE


def test_a_route_cannot_make_an_answer_cacheable() -> None:
    router = Router()
    router.add("GET", "/api/x", lambda _r: Response(200, "{}", {"cache-control": "max-age=60"}))
    response = create_handler(router)(api_event("GET", "/api/x"), None)
    assert cache_control(response) == NO_STORE
