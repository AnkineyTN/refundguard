"""app.session: the signed session cookie (api.md section 2), written once for the seller and the buyer.

Value: base64url(payload) + "." + base64url(HMAC-SHA256(key, payload)); payload `{"v":1,"typ",...claims,"exp"}`.
"""

from __future__ import annotations

import hmac
import json
from typing import Any

import pytest

from app import session
from app.errors import HttpError
from app.gateway import session_cookie
from app.schemas.generated import ApiErrorCode
from tests.seller_helpers import b64url, craft_cookie, payload_of, split_cookie

KEY = b"0123456789abcdef0123456789abcdef"
OTHER_KEY = b"fedcba9876543210fedcba9876543210"
NOW = 1_795_000_000
WEEK = 7 * 24 * 3600
SHOP = "k7m4q2xa"
OTHER_SHOP = "p3r9t5vw"


def seller_cookie(*, key: bytes = KEY, now: int = NOW, ttl: int = WEEK, shop_id: str = SHOP) -> str:
    return session.issue("seller", {"shop_id": shop_id}, ttl_s=ttl, key=key, now_s=now)


def assert_unauthenticated(
    value: str, *, typ: session.SessionType = "seller", key: bytes = KEY, now: int = NOW
) -> HttpError:
    with pytest.raises(HttpError) as caught:
        session.read(value, typ=typ, key=key, now_s=now)
    assert caught.value.status == 401
    assert caught.value.code is ApiErrorCode.unauthenticated
    return caught.value


# ------------------------------------------------------------------------------------------------- format


def test_the_value_is_base64url_payload_dot_base64url_hmac() -> None:
    value = seller_cookie()
    payload_bytes, signature = split_cookie(value)
    assert value.count(".") == 1
    assert signature == hmac.new(KEY, payload_bytes, "sha256").digest()
    assert json.loads(payload_bytes) == {"v": 1, "typ": "seller", "shop_id": SHOP, "exp": NOW + WEEK}


def test_the_payload_keys_come_in_the_order_of_api_md() -> None:
    assert list(payload_of(seller_cookie())) == ["v", "typ", "shop_id", "exp"]


def test_the_value_is_not_padded_and_is_safe_in_a_cookie() -> None:
    value = seller_cookie()
    assert "=" not in value
    session_cookie("tk_seller", value, path="/api/seller", max_age_s=60)  # the gateway refuses unsafe values


def test_buyer_cookies_use_the_same_code_with_their_own_claims() -> None:
    """C2c issues tk_buyer through the same two functions: only `typ` and the claims differ."""
    claims = {"shop_id": SHOP, "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF", "dev": "dev-nonce"}
    value = session.issue("buyer", claims, ttl_s=1800, key=KEY, now_s=NOW)
    assert list(payload_of(value)) == ["v", "typ", "shop_id", "request_id", "dev", "exp"]
    payload = session.read(value, typ="buyer", key=KEY, now_s=NOW)
    assert payload == {"v": 1, "typ": "buyer", **claims, "exp": NOW + 1800}


def test_a_genuine_cookie_reads_back() -> None:
    payload = session.read(seller_cookie(), typ="seller", key=KEY, now_s=NOW)
    assert payload == {"v": 1, "typ": "seller", "shop_id": SHOP, "exp": NOW + WEEK}


@pytest.mark.parametrize("claim", ["v", "typ", "exp"])
def test_claims_cannot_override_the_envelope(claim: str) -> None:
    with pytest.raises(ValueError):
        session.issue("seller", {"shop_id": SHOP, claim: 1}, ttl_s=WEEK, key=KEY, now_s=NOW)


def test_a_zero_or_negative_lifetime_is_refused() -> None:
    for ttl in (0, -1):
        with pytest.raises(ValueError):
            session.issue("seller", {"shop_id": SHOP}, ttl_s=ttl, key=KEY, now_s=NOW)


# ------------------------------------------------------------------------------------- never an empty key


def test_an_empty_key_never_signs_and_never_verifies() -> None:
    with pytest.raises(ValueError):
        session.issue("seller", {"shop_id": SHOP}, ttl_s=WEEK, key=b"", now_s=NOW)
    # Not even a cookie that was "signed" with the empty key (HMAC accepts one) is believed.
    forged = craft_cookie({"v": 1, "typ": "seller", "shop_id": SHOP, "exp": NOW + WEEK}, b"")
    with pytest.raises(ValueError):
        session.read(forged, typ="seller", key=b"", now_s=NOW)


# ---------------------------------------------------------------------------------------------- expiry


def test_a_cookie_is_valid_until_its_exp_and_not_at_it() -> None:
    value = seller_cookie()
    session.read(value, typ="seller", key=KEY, now_s=NOW + WEEK - 1)
    assert_unauthenticated(value, now=NOW + WEEK)
    assert_unauthenticated(value, now=NOW + WEEK + 1)
    assert_unauthenticated(value, now=NOW + 10 * WEEK)


# -------------------------------------------------------------------------------------------- tampering


def test_a_cookie_signed_with_another_key_is_refused() -> None:
    assert_unauthenticated(seller_cookie(key=OTHER_KEY))


def test_changing_the_payload_without_the_key_is_refused() -> None:
    """Swap the shop id, keep the old signature: the attack that "Shop A reads shop B" would need."""
    payload_part, _, signature_part = seller_cookie().partition(".")
    swapped = b64url(
        json.dumps({"v": 1, "typ": "seller", "shop_id": OTHER_SHOP, "exp": NOW + WEEK}, separators=(",", ":")).encode()
    )
    assert swapped != payload_part
    assert_unauthenticated(f"{swapped}.{signature_part}")


def test_extending_exp_without_the_key_is_refused() -> None:
    _, _, signature_part = seller_cookie().partition(".")
    longer = b64url(
        json.dumps({"v": 1, "typ": "seller", "shop_id": SHOP, "exp": NOW + 99 * WEEK}, separators=(",", ":")).encode()
    )
    assert_unauthenticated(f"{longer}.{signature_part}")


def test_a_signature_with_a_flipped_bit_is_refused() -> None:
    value = seller_cookie()
    payload_part = value.partition(".")[0]
    flipped = bytearray(split_cookie(value)[1])
    flipped[0] ^= 1
    assert_unauthenticated(f"{payload_part}.{b64url(bytes(flipped))}")
    session.read(value, typ="seller", key=KEY, now_s=NOW)  # the untouched original still verifies


def test_a_signature_over_other_bytes_is_refused() -> None:
    """HMAC is over the payload BYTES (api.md), not over their base64 text."""
    payload_part, _, _ = seller_cookie().partition(".")
    over_text = hmac.new(KEY, payload_part.encode(), "sha256").digest()
    assert_unauthenticated(f"{payload_part}.{b64url(over_text)}")


def test_the_signature_is_compared_in_constant_time(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, Any]] = []
    real = hmac.compare_digest

    def spy(a: Any, b: Any) -> bool:
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)
    session.read(seller_cookie(), typ="seller", key=KEY, now_s=NOW)
    assert len(calls) == 1
    assert_unauthenticated(seller_cookie(key=OTHER_KEY))
    assert len(calls) == 2


# ------------------------------------------------------------------------------------ type and version


def test_a_buyer_cookie_is_not_a_seller_cookie() -> None:
    buyer = session.issue("buyer", {"shop_id": SHOP, "request_id": "r", "dev": "d"}, ttl_s=1800, key=KEY, now_s=NOW)
    assert_unauthenticated(buyer, typ="seller")
    # And the other way round.
    assert_unauthenticated(seller_cookie(), typ="buyer")


def test_a_correctly_signed_cookie_of_the_wrong_type_is_refused() -> None:
    assert_unauthenticated(craft_cookie({"v": 1, "typ": "admin", "shop_id": SHOP, "exp": NOW + WEEK}, KEY))
    assert_unauthenticated(craft_cookie({"v": 1, "shop_id": SHOP, "exp": NOW + WEEK}, KEY))  # no typ at all


@pytest.mark.parametrize("version", [0, 2, "1", 1.0, True, None])
def test_a_correctly_signed_cookie_of_another_version_is_refused(version: Any) -> None:
    assert_unauthenticated(craft_cookie({"v": version, "typ": "seller", "shop_id": SHOP, "exp": NOW + WEEK}, KEY))


def test_a_correctly_signed_cookie_without_a_version_is_refused() -> None:
    assert_unauthenticated(craft_cookie({"typ": "seller", "shop_id": SHOP, "exp": NOW + WEEK}, KEY))


@pytest.mark.parametrize("exp", [None, "9999999999", 1_795_000_000.5, True, [], {}, -1])
def test_a_correctly_signed_cookie_with_a_bad_exp_is_refused(exp: Any) -> None:
    assert_unauthenticated(craft_cookie({"v": 1, "typ": "seller", "shop_id": SHOP, "exp": exp}, KEY))


def test_a_correctly_signed_cookie_without_exp_is_refused() -> None:
    assert_unauthenticated(craft_cookie({"v": 1, "typ": "seller", "shop_id": SHOP}, KEY))


@pytest.mark.parametrize("raw", [b"[]", b'"text"', b"5", b"null", b"true", b"not json", b"\xff\xfe", b"", b"{"])
def test_a_correctly_signed_payload_that_is_not_an_object_is_refused(raw: bytes) -> None:
    value = f"{b64url(raw)}.{b64url(hmac.new(KEY, raw, 'sha256').digest())}"
    assert_unauthenticated(value)


# ------------------------------------------------------------------------------------------- malformed


@pytest.mark.parametrize(
    "value",
    [
        "",
        ".",
        "..",
        "a",
        "a.",
        ".b",
        "a.b",
        "a.b.c",
        "abc.def.ghi",
        "!!!.???",
        "payload with spaces.sig",
        "eyJ2IjoxfQ==.AAAA",  # padded base64 is not the format
        "é.é",
        "\x00.\x00",
        "x" * 5000,
        ("x" * 3000) + "." + ("y" * 3000),
    ],
)
def test_malformed_values_are_unauthenticated(value: str) -> None:
    assert_unauthenticated(value)


def test_non_canonical_base64_is_refused() -> None:
    """Two spellings of one byte string must not both be accepted: the last character carries spare bits."""
    value = seller_cookie()
    payload_part, _, signature_part = value.partition(".")
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    last = signature_part[-1]
    # The signature is 32 bytes = 43 characters; the last character holds only 4 meaningful bits.
    twins = [c for c in alphabet if c != last and alphabet.index(c) >> 2 == alphabet.index(last) >> 2]
    assert twins, "test setup: there must be a spelling with the same meaningful bits"
    for twin in twins:
        assert_unauthenticated(f"{payload_part}.{signature_part[:-1]}{twin}")
    session.read(value, typ="seller", key=KEY, now_s=NOW)


def test_every_failure_gives_the_same_answer() -> None:
    """Nothing tells a caller which check failed."""
    answers = {
        (e.status, e.code, e.message_vi, e.details.model_dump_json())
        for e in (
            assert_unauthenticated(seller_cookie(key=OTHER_KEY)),
            assert_unauthenticated(seller_cookie(), now=NOW + 10 * WEEK),
            assert_unauthenticated(seller_cookie(), typ="buyer"),
            assert_unauthenticated("garbage"),
            assert_unauthenticated(craft_cookie({"v": 2, "typ": "seller", "shop_id": SHOP, "exp": NOW + WEEK}, KEY)),
        )
    }
    assert len(answers) == 1


# -------------------------------------------------------------------------------------- the seller helper


def test_seller_cookie_attributes_are_those_of_api_md() -> None:
    header = session.seller_set_cookie(SHOP, key=KEY, now_s=NOW)
    name_value, *attributes = [part.strip() for part in header.split(";")]
    assert name_value.startswith("tk_seller=")
    assert sorted(attributes) == sorted(["Max-Age=604800", "Path=/api/seller", "HttpOnly", "Secure", "SameSite=Lax"])


def test_the_clearing_cookie_has_max_age_zero_and_the_same_path() -> None:
    header = session.seller_clear_cookie()
    name_value, *attributes = [part.strip() for part in header.split(";")]
    assert name_value == "tk_seller="
    assert "Max-Age=0" in attributes
    assert "Path=/api/seller" in attributes
    assert {"HttpOnly", "Secure", "SameSite=Lax"} <= set(attributes)
