"""Identifier formats shared with the contract (docs/contracts/api.md section 1)."""

from __future__ import annotations

import re
import secrets

# 8 characters, no 0, 1, i, l or o. The same pattern as contracts/common.schema.json#/$defs/shop_id (which adds the
# `^` and `$` anchors); tests/test_ids.py keeps the two equal.
SHOP_ID_PATTERN = r"[a-hjkmnp-z2-9]{8}"
_SHOP_ID = re.compile(SHOP_ID_PATTERN)

# The 31 characters the pattern allows. tests/test_ids.py derives them from the pattern and compares.
SHOP_ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
SHOP_ID_LENGTH = 8


def is_shop_id(value: str) -> bool:
    # fullmatch, not `$`: "$" would also accept a trailing newline.
    return _SHOP_ID.fullmatch(value) is not None


def new_shop_id() -> str:
    """A random shop id from `secrets` (data.md `shops`). The caller writes it with `attribute_not_exists(shop_id)`
    and asks for another one if it is taken."""
    return "".join(secrets.choice(SHOP_ID_ALPHABET) for _ in range(SHOP_ID_LENGTH))


# --------------------------------------------------------------------------------------------------- ULID

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
ULID_PATTERN = r"[0-9A-HJKMNP-TV-Z]{26}"  # contracts/common.schema.json#/$defs/ulid, without the anchors
_ULID = re.compile(ULID_PATTERN)


def is_ulid(value: str) -> bool:
    return _ULID.fullmatch(value) is not None


def new_ulid(now_ms: int) -> str:
    """A ULID: 48 bits of time (`now_ms`, milliseconds since 1970) then 80 random bits from `secrets`, 26 characters.

    Two ULIDs made in one millisecond sort by their random part, not by the order they were made in; the product and
    image ids of data.md need only to be unique and to sort by creation time to the millisecond.
    """
    if not 0 <= now_ms < 1 << 48:
        raise ValueError("a ULID time is 48 bits of milliseconds")
    number = (now_ms << 80) | secrets.randbits(80)
    return "".join(_ULID_ALPHABET[(number >> shift) & 31] for shift in range(125, -1, -5))


# ------------------------------------------------------------------------------------------- order codes

# 31 characters, no 0, 1, I, L or O: a code is read from a screen or a printout and typed by hand.
_ORDER_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ORDER_CODE_PREFIX = "DH-"
_ORDER_CODE_SUFFIX_LENGTH = 6
_ORDER_CODE = re.compile(r"[A-Z0-9][A-Z0-9_-]{2,31}")  # contracts/common.schema.json#/$defs/order_code


def is_order_code(value: str) -> bool:
    return _ORDER_CODE.fullmatch(value) is not None


def new_order_code() -> str:
    """A suggested order code, `DH-` and 6 random characters from `secrets` (api.md section 1)."""
    return ORDER_CODE_PREFIX + "".join(secrets.choice(_ORDER_CODE_ALPHABET) for _ in range(_ORDER_CODE_SUFFIX_LENGTH))
