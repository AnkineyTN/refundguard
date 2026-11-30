"""GET /api/seller/me, GET /api/seller/shop-link, POST /api/seller/logout (api.md endpoints 3-5) and the cookie check
behind every seller route: the shop always comes from the signed cookie, never from the body or the URL.

`me` and `shop-link` share one check (`require_seller`), so each rejection case below is tried on both endpoints.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import pytest

from app import db
from app.main import handler
from app.routes import build_router
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import (
    EMAIL,
    OTHER_EMAIL,
    OTHER_PASSWORD,
    OTHER_PHONE,
    PASSWORD,
    PHONE,
    SHOP_NAME,
    WEEK,
    b64url,
    call,
    cookie_attributes,
    cookie_value,
    craft_cookie,
    logout,
    make_seller,
    me,
    register,
    shop_link,
    split_cookie,
)

pytestmark = pytest.mark.usefixtures("tables", "session_key", "fake_clock")

Endpoint = Callable[[str | None], dict[str, Any]]
PROTECTED: list[Endpoint] = [me, shop_link]
CREDENTIALS = {"phone": PHONE, "password": PASSWORD}
OTHER_KEY = b"another-key-another-key-another-key-0000"


def assert_unauthenticated(answer: dict[str, Any], what: object = "") -> None:
    assert answer["statusCode"] == 401, what
    assert error_code(answer) == "unauthenticated", what
    assert_matches_schema("api_error_response", json_body(answer))
    assert "cookies" not in answer


def assert_rejected_everywhere(cookie: str, what: object = "") -> None:
    for endpoint in PROTECTED:
        assert_unauthenticated(endpoint(cookie), what)


# ------------------------------------------------------------------------------------------------- 200


def test_me_returns_the_profile_of_the_logged_in_seller() -> None:
    seller = make_seller()
    response = me(seller.cookie)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("seller_profile", body)
    assert body == {
        "shop_id": seller.shop_id,
        "shop_name": SHOP_NAME,
        "full_name": "Nguyễn Thị Lan",
        "phone": PHONE,
        "email": EMAIL,
        "shop_url": f"http://localhost:5173/s/{seller.shop_id}",
        "is_demo": False,
    }


def test_me_is_a_500_when_the_account_row_has_no_email() -> None:
    """Fail closed, as login does (test_seller_login): the profile has no valid shape without the email."""
    seller = make_seller()
    db.table("accounts").update_item(Key={"phone": PHONE}, UpdateExpression="REMOVE email")
    response = me(seller.cookie)
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert PHONE not in response["body"]


def test_me_returns_the_email_on_file_for_that_seller() -> None:
    seller = make_seller(email="chu.shop+gom@example.org")
    body = json_body(me(seller.cookie))
    assert body["email"] == "chu.shop+gom@example.org"
    assert_matches_schema("seller_profile", body)


def test_me_shows_the_demo_flag_of_the_shop() -> None:
    seller = make_seller(is_demo=True)
    assert json_body(me(seller.cookie))["is_demo"] is True


def test_shop_link_returns_the_fixed_link_of_the_shop() -> None:
    seller = make_seller()
    response = shop_link(seller.cookie)
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("shop_link", body)
    assert body == {"shop_id": seller.shop_id, "shop_url": f"http://localhost:5173/s/{seller.shop_id}"}


def test_the_link_does_not_change_between_calls_or_logins() -> None:
    seller = make_seller()
    first = json_body(shop_link(seller.cookie))
    again = json_body(shop_link(seller.cookie))
    after_login = json_body(shop_link(cookie_value(call("POST", "/api/seller/login", body=CREDENTIALS))))
    assert first == again == after_login


def test_a_cookie_issued_by_login_works_as_well() -> None:
    seller = make_seller()
    login_cookie = cookie_value(call("POST", "/api/seller/login", body=CREDENTIALS))
    assert json_body(me(login_cookie))["shop_id"] == seller.shop_id


def test_a_cookie_issued_by_register_works_as_well() -> None:
    registered = register()
    assert registered["statusCode"] == 201
    assert json_body(me(cookie_value(registered))) == json_body(registered)


def test_the_answers_carry_no_cookie_and_no_password() -> None:
    seller = make_seller()
    for answer in (me(seller.cookie), shop_link(seller.cookie)):
        assert "cookies" not in answer
        assert "password" not in answer["body"]
        assert "scrypt" not in answer["body"]


# ------------------------------------------------------------------------------------------------- 401


def test_without_a_cookie_it_is_401_unauthenticated() -> None:
    make_seller()
    for endpoint in PROTECTED:
        answer = endpoint(None)
        assert_unauthenticated(answer)
        assert json_body(answer)["error"]["message_vi"]


def test_an_expired_cookie_is_rejected(fake_clock: FakeClock) -> None:
    """ "Phiên quá hạn bị từ chối" (docs/plan.md, C2): the cookie is good for 7 days and not a second more."""
    seller = make_seller()
    fake_clock.advance(WEEK - 1)
    for endpoint in PROTECTED:
        assert endpoint(seller.cookie)["statusCode"] == 200
    fake_clock.advance(1)
    assert_rejected_everywhere(seller.cookie, "at exp")
    fake_clock.advance(30 * 24 * 3600)
    assert_rejected_everywhere(seller.cookie, "long after exp")


def test_a_payload_changed_to_another_shop_is_rejected() -> None:
    """Shop A edits the shop_id inside its own cookie to read shop B: the signature no longer matches."""
    seller_a = make_seller()
    seller_b = make_seller(phone=OTHER_PHONE, shop_name="Shop B", password=OTHER_PASSWORD)
    _, _, signature_part = seller_a.cookie.partition(".")
    payload = json.loads(split_cookie(seller_a.cookie)[0])
    payload["shop_id"] = seller_b.shop_id
    tampered = f"{b64url(json.dumps(payload, separators=(',', ':')).encode())}.{signature_part}"
    assert tampered != seller_a.cookie
    for endpoint in PROTECTED:
        answer = endpoint(tampered)
        assert_unauthenticated(answer)
        assert "Shop B" not in answer["body"] and seller_b.shop_id not in answer["body"]


def test_a_cookie_with_a_wrong_signature_is_rejected() -> None:
    seller = make_seller()
    payload = json.loads(split_cookie(seller.cookie)[0])
    forgeries = [
        craft_cookie(payload, OTHER_KEY),  # signed with a key the app does not use
        craft_cookie(payload, b"x" * 40),
        seller.cookie[:-2] + ("AA" if not seller.cookie.endswith("AA") else "BB"),  # the end of the signature changed
        seller.cookie.partition(".")[0] + ".",  # signature removed
        seller.cookie.partition(".")[0],  # no dot at all
    ]
    for forged in forgeries:
        assert_rejected_everywhere(forged, forged)
    for endpoint in PROTECTED:
        assert endpoint(seller.cookie)["statusCode"] == 200  # the genuine one still works


def test_a_buyer_cookie_is_rejected_even_when_correctly_signed(session_key: bytes, fake_clock: FakeClock) -> None:
    seller = make_seller()
    buyer = craft_cookie(
        {
            "v": 1,
            "typ": "buyer",
            "shop_id": seller.shop_id,
            "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF",
            "dev": "d",
            "exp": fake_clock.epoch_s + 1800,
        },
        session_key,
    )
    assert_rejected_everywhere(buyer)  # presented under the name tk_seller


def test_a_cookie_named_tk_buyer_does_not_log_a_seller_in() -> None:
    seller = make_seller()
    for path in ("/api/seller/me", "/api/seller/shop-link"):
        event = api_event("GET", path, cookies=[f"tk_buyer={seller.cookie}"])
        assert handler(event, None)["statusCode"] == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"v": 2, "typ": "seller", "shop_id": "k7m4q2xa"},
        {"typ": "seller", "shop_id": "k7m4q2xa"},
        {"v": 1, "typ": "seller", "shop_id": "k7m4q2xa", "exp": "never"},
        {"v": 1, "typ": "seller"},  # no shop_id
        {"v": 1, "typ": "seller", "shop_id": 12345678},
        {"v": 1, "typ": "seller", "shop_id": "../../x"},
        {"v": 1, "typ": "seller", "shop_id": "K7M4Q2XA"},
        {"v": 1, "typ": "seller", "shop_id": ["k7m4q2xa"]},
        {"v": 1, "typ": "seller", "shop_id": None},
    ],
)
def test_a_correctly_signed_cookie_with_a_wrong_payload_is_rejected(
    payload: dict[str, Any], session_key: bytes, fake_clock: FakeClock
) -> None:
    complete = {"exp": fake_clock.epoch_s + WEEK, **payload}
    assert_rejected_everywhere(craft_cookie(complete, session_key), payload)


def test_garbage_is_unauthenticated() -> None:
    for garbage in ("", "x", "a.b", "a.b.c", "....", "%%%", "null", "{}", "é", "x" * 4000):
        assert_rejected_everywhere(garbage, garbage)


def test_a_session_for_a_shop_that_does_not_exist_is_unauthenticated(session_key: bytes, fake_clock: FakeClock) -> None:
    ghost = craft_cookie(
        {"v": 1, "typ": "seller", "shop_id": "p3r9t5vw", "exp": fake_clock.epoch_s + WEEK}, session_key
    )
    assert_rejected_everywhere(ghost)


def test_a_session_ends_when_its_shop_is_gone() -> None:
    seller = make_seller()
    db.table("shops").delete_item(Key={"shop_id": seller.shop_id})
    assert_rejected_everywhere(seller.cookie)


def test_every_unauthenticated_answer_is_the_same() -> None:
    make_seller()
    answers = {me(value)["body"] for value in (None, "garbage", craft_cookie({"v": 1}, OTHER_KEY))}
    assert len(answers) == 1


def test_the_first_tk_seller_cookie_wins_when_two_are_sent() -> None:
    seller_a = make_seller()
    seller_b = make_seller(phone=OTHER_PHONE, shop_name="Shop B", password=OTHER_PASSWORD)
    event = api_event("GET", "/api/seller/me", cookies=[f"tk_seller={seller_a.cookie}", f"tk_seller={seller_b.cookie}"])
    assert json_body(handler(event, None))["shop_id"] == seller_a.shop_id


# ------------------------------------------------------------------- shop A never reads shop B


def test_each_shop_sees_only_its_own_profile_and_link() -> None:
    seller_a = make_seller()
    seller_b = make_seller(phone=OTHER_PHONE, shop_name="Shop B", full_name="Người B", password=OTHER_PASSWORD)
    assert json_body(me(seller_a.cookie))["shop_id"] == seller_a.shop_id
    assert json_body(me(seller_b.cookie))["shop_id"] == seller_b.shop_id
    assert json_body(me(seller_a.cookie))["phone"] == PHONE
    assert json_body(me(seller_b.cookie))["phone"] == OTHER_PHONE
    assert json_body(me(seller_a.cookie))["email"] == EMAIL
    assert json_body(me(seller_b.cookie))["email"] == OTHER_EMAIL
    assert json_body(shop_link(seller_a.cookie))["shop_id"] == seller_a.shop_id
    assert json_body(shop_link(seller_b.cookie))["shop_id"] == seller_b.shop_id
    for answer in (me(seller_a.cookie), shop_link(seller_a.cookie)):
        assert "Shop B" not in answer["body"] and "Người B" not in answer["body"]
        assert OTHER_PHONE not in answer["body"] and seller_b.shop_id not in answer["body"]
        assert OTHER_EMAIL not in answer["body"]
    assert EMAIL not in shop_link(seller_a.cookie)["body"]  # the link has no personal data at all


@pytest.mark.parametrize("path", ["/api/seller/me", "/api/seller/shop-link"])
def test_a_shop_id_in_the_query_the_headers_or_a_body_is_ignored(path: str) -> None:
    seller_a = make_seller()
    seller_b = make_seller(phone=OTHER_PHONE, shop_name="Shop B", password=OTHER_PASSWORD)
    for answer in (
        call("GET", path, cookie=seller_a.cookie, query={"shop_id": seller_b.shop_id}),
        call("GET", path, cookie=seller_a.cookie, headers={"x-shop-id": seller_b.shop_id, "shop_id": seller_b.shop_id}),
        call("GET", path, cookie=seller_a.cookie, body={"shop_id": seller_b.shop_id}),
    ):
        assert answer["statusCode"] == 200
        assert json_body(answer)["shop_id"] == seller_a.shop_id
        assert seller_b.shop_id not in answer["body"]


def test_there_is_no_seller_route_that_takes_the_shop_from_the_url() -> None:
    """The invariant behind "shop A never reads shop B": no `/api/seller/...` path has a shop in a path parameter."""
    patterns = [route.pattern for route in build_router().routes if route.pattern.startswith("/api/seller")]
    assert patterns
    parameters = [name for pattern in patterns for name in re.findall(r"\{(\w+)\}", pattern)]
    assert not [name for name in parameters if "shop" in name]


def test_a_path_with_a_shop_in_it_is_not_a_route() -> None:
    seller = make_seller()
    for path in ("/api/seller/B/me", "/api/seller/k7m4q2xa/shop-link", "/api/seller/me/extra"):
        assert call("GET", path, cookie=seller.cookie)["statusCode"] == 404


def test_the_seller_routes_answer_only_their_methods() -> None:
    seller = make_seller()
    for method, path in (
        ("POST", "/api/seller/me"),
        ("DELETE", "/api/seller/shop-link"),
        ("GET", "/api/seller/logout"),
    ):
        assert call(method, path, cookie=seller.cookie)["statusCode"] == 404


def test_the_five_account_routes_exist_with_the_methods_of_api_md() -> None:
    wanted = {
        ("POST", "/api/seller/register"),
        ("POST", "/api/seller/login"),
        ("POST", "/api/seller/logout"),
        ("GET", "/api/seller/me"),
        ("GET", "/api/seller/shop-link"),
    }
    present = {(r.method, r.pattern) for r in build_router().routes if r.pattern.startswith("/api/seller")}
    assert wanted <= present


# ---------------------------------------------------------------------------------------------- logout


def test_logout_is_204_with_an_empty_body_and_clears_the_cookie() -> None:
    seller = make_seller()
    answer = logout(seller.cookie)
    assert answer["statusCode"] == 204
    assert answer["body"] == ""
    assert "Content-Type" not in answer["headers"]
    [cleared] = answer["cookies"]
    assert cleared.startswith("tk_seller=;")
    assert cookie_attributes(cleared) >= {"Max-Age=0", "Path=/api/seller", "HttpOnly", "Secure", "SameSite=Lax"}


def test_logout_without_a_valid_session_is_401_and_clears_nothing(session_key: bytes, fake_clock: FakeClock) -> None:
    """api.md section 5: every seller endpoint except register and login needs the cookie. The 401 carries no
    `Set-Cookie`, so a cookie that is not a good session is left alone."""
    seller = make_seller()
    base = {"v": 1, "shop_id": seller.shop_id}
    buyer = {**base, "typ": "buyer", "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "dev": "d"}
    refused: list[str | None] = [
        None,
        "",
        "garbage",
        craft_cookie({**base, "typ": "seller", "exp": fake_clock.epoch_s + WEEK}, OTHER_KEY),  # forged
        craft_cookie({**base, "typ": "seller", "exp": fake_clock.epoch_s}, session_key),  # expired right now
        craft_cookie({**buyer, "exp": fake_clock.epoch_s + 1800}, session_key),  # a buyer's session
    ]
    for cookie in refused:
        assert_unauthenticated(logout(cookie), cookie)
    assert me(seller.cookie)["statusCode"] == 200  # the real session was not touched


def test_a_cross_site_form_post_cannot_log_a_seller_out() -> None:
    """A page on another site can only submit a form to /api/seller/logout. The browser keeps a SameSite=Lax cookie
    out of a cross-site POST, so the request arrives without a session: 401, and no `Set-Cookie` that would delete
    `tk_seller` (a top-level navigation does accept one, which is why logout must not answer 204 here)."""
    event = api_event(
        "POST",
        "/api/seller/logout",
        body="confirm=1",
        headers={"content-type": "application/x-www-form-urlencoded", "origin": "https://evil.example"},
    )
    assert_unauthenticated(handler(event, None))


def test_logout_cookie_path_is_the_path_the_cookie_was_set_with() -> None:
    registered = register()
    set_with = [a for a in cookie_attributes(registered["cookies"][0]) if a.startswith("Path=")]
    cleared = [a for a in cookie_attributes(logout(cookie_value(registered))["cookies"][0]) if a.startswith("Path=")]
    assert set_with == cleared == ["Path=/api/seller"]


def test_logout_needs_no_json_body() -> None:
    seller = make_seller()
    assert call("POST", "/api/seller/logout", cookie=seller.cookie, body=None)["statusCode"] == 204
    assert call("POST", "/api/seller/logout", cookie=seller.cookie, body={})["statusCode"] == 204
