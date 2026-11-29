"""Signed session cookies (docs/contracts/api.md section 2), one implementation for the seller and the buyer.

Value: `base64url(payload) + "." + base64url(HMAC-SHA256(key, payload))`, both parts without padding. The payload
is JSON, `{"v": 1, "typ": <"seller"|"buyer">, ...claims, "exp": <epoch seconds>}`, and the HMAC covers the payload
BYTES exactly as they were written, so there is no second serialization to get wrong.

`issue` builds a value and `read` checks one. `read` answers every failure the same way, `401 unauthenticated`: a
bad signature, the wrong `typ` or `v`, an expired `exp` and a malformed value look identical to the caller. The
signature is compared with `hmac.compare_digest`, and the payload is not parsed until the signature is good.

C2a uses it for `tk_seller`; C2c issues `tk_buyer` with `issue("buyer", {...claims}, ...)` and reads it with
`read(value, typ="buyer", ...)`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from typing import Any, Literal, TypeGuard

from app import clock
from app.errors import unauthenticated
from app.gateway import Request, expired_cookie, session_cookie
from app.ids import is_shop_id
from app.signing_key import get_signing_key

SessionType = Literal["seller", "buyer"]

SESSION_VERSION = 1
MAX_VALUE_LENGTH = 1024  # a real cookie is about 130 characters (seller) to 250 (buyer)
_ENVELOPE_KEYS = frozenset({"v", "typ", "exp"})
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
_SIGNATURE_BYTES = hashlib.sha256().digest_size

SELLER_COOKIE = "tk_seller"
SELLER_COOKIE_PATH = "/api/seller"
SELLER_SESSION_S = 7 * 24 * 60 * 60  # api.md section 2: 7 days


# ------------------------------------------------------------------------------------------- base64url


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes | None:
    """The bytes behind `text`, or None unless `text` is exactly what `_encode` would write for them.

    Python's decoder is forgiving (it skips characters outside the alphabet and accepts spare bits), which would let
    several different cookie values mean the same thing. Checking the alphabet first and re-encoding after keeps one
    spelling per value.
    """
    if not _BASE64URL.fullmatch(text):
        return None
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        return None
    return raw if _encode(raw) == text else None


# ------------------------------------------------------------------------------------------ issue / read


def issue(typ: SessionType, claims: Mapping[str, Any], *, ttl_s: int, key: bytes, now_s: int) -> str:
    """A cookie value for `typ` with `claims`, good for `ttl_s` seconds from `now_s`."""
    if not key:
        raise ValueError("refusing to sign with an empty key")
    if ttl_s <= 0:
        raise ValueError("a session must live for a positive number of seconds")
    if _ENVELOPE_KEYS & claims.keys():
        raise ValueError("claims must not use the keys v, typ or exp")
    payload = {"v": SESSION_VERSION, "typ": typ, **claims, "exp": now_s + ttl_s}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(key, raw, hashlib.sha256).digest()
    return f"{_encode(raw)}.{_encode(signature)}"


def _is_int(value: object) -> TypeGuard[int]:
    """A real integer: JSON `true` and `1.0` are not, although Python says `True == 1` and `1.0 == 1`."""
    return isinstance(value, int) and not isinstance(value, bool)


def read(value: str, *, typ: SessionType, key: bytes, now_s: int) -> dict[str, Any]:
    """The payload of a genuine, unexpired cookie of type `typ`; anything else raises `401 unauthenticated`."""
    if not key:
        raise ValueError("refusing to verify with an empty key")
    if len(value) > MAX_VALUE_LENGTH:
        raise unauthenticated()
    payload_text, dot, signature_text = value.partition(".")
    if not dot or "." in signature_text:
        raise unauthenticated()
    raw = _decode(payload_text)
    signature = _decode(signature_text)
    if raw is None or signature is None or len(signature) != _SIGNATURE_BYTES:
        raise unauthenticated()
    expected = hmac.new(key, raw, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, signature):
        raise unauthenticated()
    # The signature is good, so these bytes are what this service wrote. Still check them: a bug or an old format
    # must not be accepted just because it carries a valid signature.
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        raise unauthenticated() from None
    if not isinstance(payload, dict):
        raise unauthenticated()
    version, exp = payload.get("v"), payload.get("exp")
    if not _is_int(version) or version != SESSION_VERSION or payload.get("typ") != typ:
        raise unauthenticated()
    if not _is_int(exp) or exp <= now_s:
        raise unauthenticated()
    return payload


# ---------------------------------------------------------------------------------------- the seller


def seller_set_cookie(shop_id: str, *, key: bytes, now_s: int) -> str:
    """The `Set-Cookie` value that logs a seller in: `tk_seller`, HttpOnly, Secure, SameSite=Lax, 7 days."""
    value = issue("seller", {"shop_id": shop_id}, ttl_s=SELLER_SESSION_S, key=key, now_s=now_s)
    return session_cookie(SELLER_COOKIE, value, path=SELLER_COOKIE_PATH, max_age_s=SELLER_SESSION_S)


def seller_clear_cookie() -> str:
    """The `Set-Cookie` value that removes `tk_seller` (same name and path, Max-Age=0)."""
    return expired_cookie(SELLER_COOKIE, path=SELLER_COOKIE_PATH)


def require_seller(request: Request) -> str:
    """The `shop_id` of the logged-in seller, taken from the signed `tk_seller` cookie.

    Every seller route starts with this call and uses the result; none reads a shop id from the body, the query or
    the URL (docs/contracts/data.md section 4). Raises `401 unauthenticated` when there is no cookie, or when the
    cookie is bad, forged, expired or of another type. No cookie is rejected before the key is fetched.
    """
    value = request.cookies.get(SELLER_COOKIE)
    if not value:
        raise unauthenticated()
    payload = read(value, typ="seller", key=get_signing_key(), now_s=clock.epoch_s())
    shop_id = payload.get("shop_id")
    if not isinstance(shop_id, str) or not is_shop_id(shop_id):
        raise unauthenticated()
    return shop_id
