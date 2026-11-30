"""Call the seller endpoints through the Lambda handler, and build cookies the way the contract describes them.

`craft_cookie` signs on its own (HMAC-SHA256 over the payload bytes, api.md section 2) instead of calling app code,
so a test that builds a cookie with it also checks that the app and the contract agree.

`make_seller` is for tests of OTHER endpoints (C2b products and orders, C2c requests) that need a seller to exist and
a session cookie to send: it writes the two rows and signs a cookie directly, with no scrypt and no endpoint call.
It needs the `tables` and `session_key` fixtures.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app import clock, crypto, db, ids
from app.main import handler
from app.signing_key import get_signing_key
from tests.events import api_event

PHONE = "0912345678"
OTHER_PHONE = "0987654321"
EMAIL = "shop.gomsu@example.com"  # the email of the seller with PHONE (the one in contracts/examples/valid)
OTHER_EMAIL = "chu.shop@example.org"  # the email of the seller with OTHER_PHONE
PASSWORD = "mat-khau-cua-lan"
OTHER_PASSWORD = "mat-khau-cua-minh"
FULL_NAME = "Nguyễn Thị Lan"
SHOP_NAME = "Gốm Lan Bát Tràng"

COOKIE = "tk_seller"
WEEK = 7 * 24 * 3600


def email_for(phone: object) -> str:
    """The email a test seller gets by default: each of the two usual phones has its own, so two sellers in one test
    never share an address unless the test says so."""
    return {PHONE: EMAIL, OTHER_PHONE: OTHER_EMAIL}.get(phone, EMAIL) if isinstance(phone, str) else EMAIL


@dataclass(frozen=True)
class Seller:
    shop_id: str
    phone: str
    password: str
    cookie: str  # the value of tk_seller; pass it as `cookie=` to `call`
    email: str = EMAIL


_PASSWORD_HASHES: dict[str, str] = {}


def password_hash_of(password: str) -> str:
    """The scrypt hash of `password`, made once per test process."""
    if password not in _PASSWORD_HASHES:
        _PASSWORD_HASHES[password] = crypto.hash_password(password)
    return _PASSWORD_HASHES[password]


def make_seller(
    *,
    phone: str = PHONE,
    password: str = PASSWORD,
    shop_name: str = SHOP_NAME,
    full_name: str = FULL_NAME,
    email: str | None = None,
    shop_id: str | None = None,
    is_demo: bool = False,
) -> Seller:
    """A seller who is already registered and logged in: the `accounts` and `shops` rows of data.md, and a cookie."""
    shop_id = shop_id or ids.new_shop_id()
    email = email or email_for(phone)
    created_at = clock.iso_utc(clock.now())
    db.table("shops").put_item(
        Item={
            "shop_id": shop_id,
            "shop_name": shop_name,
            "owner_phone": phone,
            "is_demo": is_demo,
            "created_at": created_at,
        }
    )
    db.table("accounts").put_item(
        Item={
            "phone": phone,
            "shop_id": shop_id,
            "full_name": full_name,
            "email": email,
            "password_hash": password_hash_of(password),
            "created_at": created_at,
        }
    )
    payload = {"v": 1, "typ": "seller", "shop_id": shop_id, "exp": clock.epoch_s() + WEEK}
    return Seller(shop_id, phone, password, craft_cookie(payload, get_signing_key()), email)


def register_body(**changes: Any) -> dict[str, Any]:
    """A valid register body. The email follows the phone (see `email_for`) unless `email=` is given."""
    body: dict[str, Any] = {
        "full_name": FULL_NAME,
        "phone": PHONE,
        "email": email_for(changes.get("phone", PHONE)),
        "shop_name": SHOP_NAME,
        "password": PASSWORD,
    }
    body.update(changes)
    return body


def call(
    method: str,
    path: str,
    *,
    body: Any = None,
    cookie: str | None = None,
    query: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """One request through `app.main.handler`. `cookie` is the VALUE of tk_seller."""
    cookies = [f"{COOKIE}={cookie}"] if cookie is not None else []
    return handler(api_event(method, path, body=body, cookies=cookies, query=query, headers=headers), None)


def register(**changes: Any) -> dict[str, Any]:
    return call("POST", "/api/seller/register", body=register_body(**changes))


def login(phone: str = PHONE, password: str = PASSWORD) -> dict[str, Any]:
    return call("POST", "/api/seller/login", body={"phone": phone, "password": password})


def me(cookie: str | None = None) -> dict[str, Any]:
    return call("GET", "/api/seller/me", cookie=cookie)


def shop_link(cookie: str | None = None) -> dict[str, Any]:
    return call("GET", "/api/seller/shop-link", cookie=cookie)


def logout(cookie: str | None = None) -> dict[str, Any]:
    return call("POST", "/api/seller/logout", cookie=cookie)


def set_cookie(response: Mapping[str, Any]) -> str:
    """The one Set-Cookie of a response, as the string API Gateway hands to the browser."""
    cookies = response.get("cookies")
    assert isinstance(cookies, list) and len(cookies) == 1, f"expected one Set-Cookie, got {cookies!r}"
    assert isinstance(cookies[0], str)
    return cookies[0]


def cookie_value(response: Mapping[str, Any]) -> str:
    """The value of tk_seller in the Set-Cookie of a response."""
    header = set_cookie(response)
    name, _, rest = header.partition("=")
    assert name == COOKIE
    return rest.split(";", 1)[0]


def cookie_attributes(header: str) -> set[str]:
    """Everything after `name=value;` as a set, e.g. {"HttpOnly", "Secure", "Path=/api/seller"}."""
    return {part.strip() for part in header.split(";")[1:]}


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def split_cookie(value: str) -> tuple[bytes, bytes]:
    """(payload bytes, signature bytes) of a cookie value."""
    payload, _, signature = value.partition(".")
    return b64url_decode(payload), b64url_decode(signature)


def payload_of(value: str) -> dict[str, Any]:
    payload = json.loads(split_cookie(value)[0])
    assert isinstance(payload, dict)
    return payload


def craft_cookie(payload: Mapping[str, Any], key: bytes) -> str:
    """`base64url(payload).base64url(HMAC-SHA256(key, payload))`, written out from api.md section 2."""
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return f"{b64url(raw)}.{b64url(hmac.new(key, raw, hashlib.sha256).digest())}"


def keyed_hash(key: bytes, value: str) -> str:
    """phone_hash / ip_hash of data.md: HMAC-SHA256, cut to 32 hex characters."""
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
