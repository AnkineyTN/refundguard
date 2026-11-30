"""app.ids: identifier formats shared with the contract (docs/contracts/api.md section 1)."""

from __future__ import annotations

import re
import secrets

import pytest

from app.ids import SHOP_ID_ALPHABET, SHOP_ID_PATTERN, is_shop_id, new_shop_id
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


# ------------------------------------------------------------------------------------------ new_shop_id


def test_the_alphabet_constant_is_the_one_the_pattern_describes() -> None:
    derived = "".join(ch for ch in "abcdefghijklmnopqrstuvwxyz0123456789" if re.fullmatch(SHOP_ID_PATTERN, ch * 8))
    assert SHOP_ID_ALPHABET == derived
    assert len(SHOP_ID_ALPHABET) == len(set(SHOP_ID_ALPHABET)) == 31


def test_new_shop_ids_match_the_contract() -> None:
    drawn = [new_shop_id() for _ in range(2000)]
    assert all(is_shop_id(value) for value in drawn)
    assert all(re.fullmatch(BUNDLE["$defs"]["shop_id"]["pattern"], value) for value in drawn)
    assert len(set(drawn)) == len(drawn)  # 31^8 possibilities: 2000 draws never repeat in practice


def test_every_character_of_the_alphabet_gets_used() -> None:
    seen = {ch for _ in range(400) for ch in new_shop_id()}
    assert seen == set(SHOP_ID_ALPHABET)


def test_new_shop_id_draws_from_secrets_not_from_random(monkeypatch: pytest.MonkeyPatch) -> None:
    alphabets: list[str] = []

    def pick(alphabet: str) -> str:
        alphabets.append(alphabet)
        return alphabet[0]

    monkeypatch.setattr(secrets, "choice", pick)
    assert new_shop_id() == "aaaaaaaa"
    assert alphabets == [SHOP_ID_ALPHABET] * 8
