"""app.ids: identifier formats shared with the contract (docs/contracts/api.md section 1)."""

from __future__ import annotations

import re

import pytest

from app.ids import SHOP_ID_PATTERN, is_shop_id
from tests.contract_schema import BUNDLE


def test_shop_id_pattern_is_the_one_in_the_contract() -> None:
    assert BUNDLE["$defs"]["shop_id"]["pattern"] == f"^{SHOP_ID_PATTERN}$"


@pytest.mark.parametrize("shop_id", ["k7m4q2xa", "22222222", "abcdefgh", "zzzzzzzz", "hjkmnpqr"])
def test_valid_shop_ids(shop_id: str) -> None:
    assert is_shop_id(shop_id)


@pytest.mark.parametrize(
    "shop_id",
    [
        "",
        "k7m4q2x",  # 7 characters
        "k7m4q2xaa",  # 9 characters
        "K7M4Q2XA",  # upper case
        "k7m4q2x0",  # 0, 1, i, l and o are not in the alphabet
        "k7m4q2x1",
        "k7m4q2xi",
        "k7m4q2xl",
        "k7m4q2xo",
        "k7m4q2xa\n",  # `$` would accept a trailing newline; the check must not
        "\nk7m4q2xa",
        "k7m4q2xá",
        "k7m4q2x ",
        "k7m4-2xa",
    ],
)
def test_invalid_shop_ids(shop_id: str) -> None:
    assert not is_shop_id(shop_id)


def test_the_alphabet_has_no_confusing_characters() -> None:
    alphabet = "".join(ch for ch in "abcdefghijklmnopqrstuvwxyz0123456789" if re.fullmatch(SHOP_ID_PATTERN, ch * 8))
    assert alphabet == "abcdefghjkmnpqrstuvwxyz23456789"
