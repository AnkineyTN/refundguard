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
