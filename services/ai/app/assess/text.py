"""Small text helpers for the Vietnamese explanations."""

from __future__ import annotations

import re

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_SPACES = re.compile(r"\s+")

MAX_SENTENCES = 2
MAX_EXPLANATION_CHARS = 300


def clean(text: str) -> str:
    """Collapse every run of whitespace (line breaks included) into one space."""
    return _SPACES.sub(" ", text).strip()


def limit_sentences(text: str, *, max_chars: int = MAX_EXPLANATION_CHARS, max_sentences: int = MAX_SENTENCES) -> str:
    """At most ``max_sentences`` sentences and ``max_chars`` characters, cut at a sentence boundary.

    Sentences are added while they fit. When even the first sentence is too long, it is cut at the last space
    before the limit and ends with an ellipsis. Returns an empty string for empty input.
    """
    text = clean(text)
    if not text:
        return ""
    sentences = [s for s in _SENTENCE_END.split(text) if s][:max_sentences]
    kept: list[str] = []
    for sentence in sentences:
        candidate = " ".join([*kept, sentence])
        if len(candidate) > max_chars:
            break
        kept.append(sentence)
    if kept:
        return " ".join(kept)
    first = sentences[0]
    cut = first[: max_chars - 1]
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    return cut.rstrip(" ,;:.") + "…"
