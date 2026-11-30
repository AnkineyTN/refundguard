"""app.crypto: scrypt password hashes (api.md section 2, data.md `accounts`) and the keyed hash of `counters`."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import unicodedata
from typing import Any

import pytest

from app import crypto
from tests.seller_helpers import keyed_hash

PASSWORD = "mat-khau-cua-lan"
STORED_FORMAT = re.compile(r"scrypt\$16384\$8\$1\$([A-Za-z0-9+/]{22}==)\$([A-Za-z0-9+/]{43}=)")
KEY = b"0123456789abcdef0123456789abcdef"


def parts(stored: str) -> tuple[bytes, bytes]:
    found = STORED_FORMAT.fullmatch(stored)
    assert found is not None, stored
    return base64.b64decode(found[1]), base64.b64decode(found[2])


# ----------------------------------------------------------------------------------------------- scrypt


def test_hash_has_the_documented_format() -> None:
    stored = crypto.hash_password(PASSWORD)
    salt, digest = parts(stored)
    assert len(salt) == 16
    assert len(digest) == 32
    # Recomputed here with the parameters of api.md: n=2^14, r=8, p=1, dklen=32.
    assert digest == hashlib.scrypt(PASSWORD.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def test_the_stored_hash_does_not_contain_the_password() -> None:
    assert PASSWORD not in crypto.hash_password(PASSWORD)


def test_every_hash_has_its_own_salt() -> None:
    first, second = crypto.hash_password(PASSWORD), crypto.hash_password(PASSWORD)
    assert first != second
    assert parts(first)[0] != parts(second)[0]


def test_the_salt_comes_from_secrets_not_from_random(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []

    def fixed(size: int) -> bytes:
        asked.append(size)
        return bytes(range(size))

    monkeypatch.setattr(secrets, "token_bytes", fixed)
    salt, _ = parts(crypto.hash_password(PASSWORD))
    assert asked == [16]
    assert salt == bytes(range(16))


def test_the_right_password_verifies() -> None:
    assert crypto.verify_password(PASSWORD, crypto.hash_password(PASSWORD))


@pytest.mark.parametrize("wrong", ["", "mat-khau-cua-lam", PASSWORD + " ", " " + PASSWORD, PASSWORD.upper(), "x"])
def test_a_wrong_password_does_not_verify(wrong: str) -> None:
    assert not crypto.verify_password(wrong, crypto.hash_password(PASSWORD))


def test_the_comparison_is_constant_time(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[bytes, bytes]] = []
    real = hmac.compare_digest

    def spy(a: Any, b: Any) -> bool:
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)
    stored = crypto.hash_password(PASSWORD)
    assert crypto.verify_password(PASSWORD, stored)
    assert len(calls) == 1


def test_one_vietnamese_password_typed_two_ways_is_the_same_password() -> None:
    """A phone and a laptop can type "ế" as one character or as e + two marks. Both must log in."""
    composed = "mật-khẩu-của-Lan-ế"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed
    stored = crypto.hash_password(composed)
    assert crypto.verify_password(decomposed, stored)
    assert crypto.verify_password(composed, crypto.hash_password(decomposed))


def test_long_and_non_ascii_passwords_work() -> None:
    password = "Ư" * 72
    assert crypto.verify_password(password, crypto.hash_password(password))


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "x",
        PASSWORD,  # a raw password is never a valid stored hash
        "scrypt",
        "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==",  # a part missing
        "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 43 + "=$extra",  # a part too many
        "bcrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 43 + "=",  # another scheme
        "scrypt$16384$8$1$not base64!$" + "A" * 43 + "=",
        "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$not base64!",
        "scrypt$16384$8$1$AAAA$" + "A" * 43 + "=",  # a salt of 3 bytes
        "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAA",  # a digest of 3 bytes
        "scrypt$abc$8$1$AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 43 + "=",
        "scrypt$16384$8$x$AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 43 + "=",
        "scrypt$-16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$" + "A" * 43 + "=",
    ],
)
def test_a_malformed_stored_hash_never_verifies_and_never_raises(stored: str) -> None:
    assert crypto.verify_password(PASSWORD, stored) is False


@pytest.mark.parametrize("parameters", ["32768$8$1", "16384$16$1", "16384$8$2", "1073741824$8$1", "0$8$1", "16383$8$1"])
def test_only_the_documented_cost_parameters_are_accepted(parameters: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The cost comes from this code, never from a stored value that could ask for gigabytes of memory."""
    ran: list[Any] = []

    def refuse(*args: Any, **kwargs: Any) -> bytes:
        ran.append((args, kwargs))
        return b""

    monkeypatch.setattr(hashlib, "scrypt", refuse)
    salt = base64.b64encode(bytes(16)).decode()
    digest = base64.b64encode(bytes(32)).decode()
    assert crypto.verify_password(PASSWORD, f"scrypt${parameters}${salt}${digest}") is False
    assert ran == []


# ------------------------------------------------------------------------------- the stand-in for an unknown phone


def test_the_dummy_hash_is_well_formed_and_never_matches() -> None:
    parts(crypto.DUMMY_PASSWORD_HASH)
    for password in (PASSWORD, "", "x" * 72, crypto.DUMMY_PASSWORD_HASH):
        assert crypto.verify_password(password, crypto.DUMMY_PASSWORD_HASH) is False


def test_checking_against_the_dummy_hash_costs_one_scrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    """A login for a phone nobody registered must take as long as one for a registered phone."""
    calls: list[int] = []
    real = hashlib.scrypt

    def counting(*args: Any, **kwargs: Any) -> bytes:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", counting)
    crypto.verify_password(PASSWORD, crypto.DUMMY_PASSWORD_HASH)
    assert calls == [1]
    calls.clear()
    stored = crypto.hash_password(PASSWORD)
    calls.clear()
    crypto.verify_password("sai-mat-khau", stored)
    assert calls == [1]


# ------------------------------------------------------------------------------------------------ keyed hash


def test_keyed_hash_is_hmac_sha256_cut_to_32_hex_characters() -> None:
    phone = "0912345678"
    expected = hmac.new(KEY, phone.encode(), hashlib.sha256).hexdigest()[:32]
    assert crypto.keyed_hash(KEY, phone) == expected
    assert re.fullmatch(r"[0-9a-f]{32}", expected)
    assert crypto.keyed_hash(KEY, phone) == keyed_hash(KEY, phone)  # the helper the other tests use


def test_keyed_hash_depends_on_the_key_and_on_the_value() -> None:
    assert crypto.keyed_hash(KEY, "0912345678") != crypto.keyed_hash(KEY, "0912345679")
    assert crypto.keyed_hash(KEY, "0912345678") != crypto.keyed_hash(KEY + b"x", "0912345678")
    assert crypto.keyed_hash(KEY, "0912345678") == crypto.keyed_hash(KEY, "0912345678")


def test_keyed_hash_does_not_show_its_input() -> None:
    assert "0912345678" not in crypto.keyed_hash(KEY, "0912345678")


def test_keyed_hash_refuses_an_empty_key() -> None:
    with pytest.raises(ValueError):
        crypto.keyed_hash(b"", "0912345678")
