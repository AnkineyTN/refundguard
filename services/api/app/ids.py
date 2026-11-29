"""Identifier formats shared with the contract (docs/contracts/api.md section 1)."""

from __future__ import annotations

import re

# 8 characters, no 0, 1, i, l or o. The same pattern as contracts/common.schema.json#/$defs/shop_id (which adds the
# `^` and `$` anchors); tests/test_ids.py keeps the two equal.
SHOP_ID_PATTERN = r"[a-hjkmnp-z2-9]{8}"
_SHOP_ID = re.compile(SHOP_ID_PATTERN)


def is_shop_id(value: str) -> bool:
    # fullmatch, not `$`: "$" would also accept a trailing newline.
    return _SHOP_ID.fullmatch(value) is not None
