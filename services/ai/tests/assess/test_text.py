"""``limit_sentences``: at most 2 sentences and 300 characters, cut at a sentence boundary."""

from __future__ import annotations

import pytest

from app.assess.text import clean, limit_sentences


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Một câu.", "Một câu."),
        ("Câu một. Câu hai.", "Câu một. Câu hai."),
        ("Câu một. Câu hai. Câu ba.", "Câu một. Câu hai."),
        ("Câu một!  Câu hai?\nCâu ba.", "Câu một! Câu hai?"),
        ("  khoảng   trắng \n thừa  ", "khoảng trắng thừa"),
        ("", ""),
        ("   ", ""),
        ("Không có dấu chấm cuối", "Không có dấu chấm cuối"),
    ],
)
def test_sentence_limit(text: str, expected: str) -> None:
    assert limit_sentences(text) == expected


def test_a_second_sentence_that_does_not_fit_is_dropped_whole() -> None:
    first = "a" * 200 + "."
    second = "b" * 150 + "."
    assert limit_sentences(f"{first} {second}") == first


def test_a_single_sentence_over_the_limit_is_cut_at_a_space_with_an_ellipsis() -> None:
    cut = limit_sentences("từ " * 200)
    assert len(cut) <= 300
    assert cut.endswith("…")
    assert not cut.endswith(" …")


def test_the_character_limit_is_a_parameter() -> None:
    assert limit_sentences("Câu một. Câu hai.", max_chars=10) == "Câu một."
    assert len(limit_sentences("x" * 500, max_chars=400)) <= 400


def test_clean_collapses_whitespace() -> None:
    assert clean(" a \t b\n\nc ") == "a b c"
