"""F2: a request sent again after the seller reopened it captures with its new session.

The buyer's browser is a cookie jar: a cookie is replaced by one of the same name and `Path`, and sent back on every
call under that path. These tests play the whole round with such a jar: send (20), capture, reopen (16), send (20)
again for the same order and lines, then (21) and (24).
"""

from __future__ import annotations

from typing import Any

import pytest

from app import db
from tests.capture.helpers import (
    BUYER_COOKIE,
    Shop,
    Started,
    buyer_call,
    cookie_of,
    get_session,
    make_shop,
    many_lines,
    next_beat,
    start,
    submit,
)
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.handoff.test_handoff import create, redeem, token_of
from tests.seller_helpers import call

pytestmark = pytest.mark.usefixtures("_moto")


class Jar:
    """The cookies of one browser: keyed by (name, Path), replaced by the same key, dropped on Max-Age=0."""

    def __init__(self) -> None:
        self.cookies: dict[tuple[str, str], str] = {}
        self.attributes: dict[tuple[str, str], str] = {}

    def take(self, response: dict[str, Any]) -> None:
        for header in response.get("cookies") or []:
            first, *attrs = [part.strip() for part in header.split(";")]
            name, _, value = first.partition("=")
            path = next(a.split("=", 1)[1] for a in attrs if a.lower().startswith("path="))
            key = (name, path)
            if any(a.lower() == "max-age=0" for a in attrs):
                self.cookies.pop(key, None)
            else:
                self.cookies[key] = value
                self.attributes[key] = ";".join(sorted(a.lower() for a in attrs if not a.lower().startswith("max-age")))

    def call(self, method: str, path: str, *, body: Any = None) -> dict[str, Any]:
        sent = [v for (n, p), v in self.cookies.items() if n == BUYER_COOKIE and path.startswith(p)]
        assert len(sent) <= 1, "two tk_buyer cookies would be sent"
        response = buyer_call(method, path, body=body, cookie=sent[0] if sent else None)
        self.take(response)
        return response

    def send(self, shop: Shop) -> dict[str, Any]:
        """Endpoint 20 for every line of the order."""
        response = submit(shop)
        self.take(response)
        return response


def reopen(started: Started) -> None:
    response = call("POST", f"/api/seller/requests/{started.request_id}/reopen", cookie=started.shop.seller.cookie)
    assert response["statusCode"] == 200, response["body"]


def request_ids(shop: Shop) -> set[str]:
    return {str(row["request_id"]) for row in db.query_by_shop("requests", shop.shop_id, newest_first=True, limit=10)}


def only(ids: set[str]) -> str:
    (one,) = ids
    return one


def assert_fresh_session(jar: Jar, old_request_id: str, shop: Shop) -> None:
    """(21) and (24) through the jar are those of a new request: open, nothing captured, beat 1 released."""
    assert len(request_ids(shop) - {old_request_id}) == 1  # (20) wrote a second request
    session = jar.call("GET", "/api/buyer/session")
    assert session["statusCode"] == 200, session["body"]
    view = json_body(session)
    assert_matches_schema("buyer_session", view)
    assert view["status"] == "open" and view["current_beat"] is None
    assert all(beat["status"] == "pending" for beat in view["beats"])
    beat = jar.call("POST", "/api/buyer/session/beats/next", body={"camera_ready": True})
    assert beat["statusCode"] == 200, beat["body"]
    assert json_body(beat)["index"] == 1


def test_the_second_send_replaces_the_cookie_and_gives_a_fresh_session() -> None:
    shop = make_shop(many_lines(2))
    jar = Jar()
    first = jar.send(shop)
    assert first["statusCode"] == 201, first["body"]
    old = Started(shop, only(request_ids(shop)), cookie_of(first))
    assert next_beat(old)["statusCode"] == 200  # a beat of the first round
    assert jar.call("GET", "/api/buyer/session")["statusCode"] == 200

    reopen(old)
    assert jar.call("GET", "/api/buyer/session")["statusCode"] == 410  # what the buyer saw at /done
    attributes_before = dict(jar.attributes)

    second = jar.send(shop)
    assert second["statusCode"] == 201, second["body"]
    assert json_body(second)["capture_required"] is True
    assert len(second["cookies"]) == 1 and second["cookies"][0].startswith(f"{BUYER_COOKIE}=")
    assert jar.attributes == attributes_before  # same Path and attributes as the first Set-Cookie
    assert jar.cookies == {(BUYER_COOKIE, "/api/buyer"): cookie_of(second)}  # replaced, not added

    assert_fresh_session(jar, old.request_id, shop)


def test_a_session_that_started_with_a_handoff_is_replaced_the_same_way() -> None:
    shop = make_shop(many_lines(1))
    first = submit(shop)
    desktop = Started(shop, only(request_ids(shop)), cookie_of(first))
    phone_response = redeem(token_of(create(desktop)))  # (23): the phone's first cookie comes from the handoff
    assert phone_response["statusCode"] == 200, phone_response["body"]
    phone = Jar()
    phone.take(phone_response)
    assert phone.call("GET", "/api/buyer/session")["statusCode"] == 200

    reopen(desktop)
    assert phone.call("GET", "/api/buyer/session")["statusCode"] == 410
    second = phone.send(shop)
    assert second["statusCode"] == 201, second["body"]
    assert len(phone.cookies) == 1

    assert_fresh_session(phone, desktop.request_id, shop)


def test_the_old_cookie_alone_still_says_expired() -> None:
    """What the buyer sees when the old cookie is the one sent: the session of the reopened request is over."""
    old = start(make_shop(many_lines(1)))
    reopen(old)
    response = get_session(old)
    assert response["statusCode"] == 410 and error_code(response) == "session_expired"
