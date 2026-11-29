"""The code re-check of the model's answer, and the cleaning of the free text it returns.

``check_model_output`` is what makes the model's answer safe to use (AGENTS.md rule 6): it is only accepted when it
has exactly the ``product_id`` of the input, in the same order, each once, and only a group (b) item has a
``wrong_item_kind``. The caller never repairs a wrong answer, it falls back.

The two text fields (the damage location, which is read aloud in the instructions and sent on to the beat
checker, and the note for the seller) are written by the model from the buyer's own words. ``clean_location``
and ``clean_note`` keep them to plain text, so that nothing a complaint smuggles into them can look like
markup, a placeholder or a control character later on.
"""

from __future__ import annotations

import unicodedata

from app.challenge.wording import MAX_LOCATION_CHARS
from app.classify.model_output import ClassifyModelOutput
from app.schemas.generated import ClassifyInput, ComplaintGroup

MAX_LOCATION_WORDS = 8
"""A damage location is a noun phrase such as "đường may vai trái"; anything longer is not one."""
MAX_NOTE_CHARS = 160

DEFAULT_MISMATCH_NOTE_VI = "Nội dung khiếu nại có vẻ không khớp với sản phẩm trong đơn."
"""Shown to the seller when the model raised the mismatch flag but wrote no usable note."""

_LOCATION_PUNCTUATION = frozenset(" -,.")
_NOTE_DROPPED = frozenset("<>{}")


def check_model_output(output: ClassifyModelOutput, input: ClassifyInput) -> str | None:
    """``None`` when the answer is usable, otherwise a short reason code for the log.

    - one entry per input item: not fewer (``missing_item``), not more (``extra_item``);
    - no ``product_id`` twice (``duplicate_item``) or that the input does not have (``unknown_item``);
    - the same order as the input (``wrong_order``);
    - only a group (b) item has a ``wrong_item_kind`` (``kind_without_wrong_item``).
    """
    expected = [item.product_id for item in input.items]
    returned = [item.product_id for item in output.items]
    if returned != expected:
        if len(set(returned)) != len(returned):
            return "duplicate_item"
        if not set(returned) <= set(expected):
            return "unknown_item"
        if len(returned) < len(expected):
            return "missing_item"
        if len(returned) > len(expected):
            return "extra_item"
        return "wrong_order"
    for item in output.items:
        if item.wrong_item_kind is not None and item.group is not ComplaintGroup.wrong_item:
            return "kind_without_wrong_item"
    return None


def clean_location(text: str | None) -> str | None:
    """The damage location as plain words: letters, digits, spaces, hyphens, commas and full stops, at most 8 words.

    Anything else (quotes, brackets, braces, angle brackets, symbols, emoji, control and zero-width characters)
    becomes a space. ``None`` when nothing is left or when what is left is too long to be a place on a product.
    """
    if text is None:
        return None
    kept = [
        ch if unicodedata.category(ch)[0] in "LMN" or ch in _LOCATION_PUNCTUATION else " "
        for ch in unicodedata.normalize("NFC", text)
    ]
    cleaned = " ".join("".join(kept).split()).strip(" -,.")
    if not cleaned or len(cleaned.split()) > MAX_LOCATION_WORDS or len(cleaned) > MAX_LOCATION_CHARS:
        return None
    return cleaned


def clean_note(text: str | None) -> str | None:
    """The note for the seller without angle brackets, braces, control or zero-width characters, in one line."""
    if text is None:
        return None
    kept = [
        " " if ch in _NOTE_DROPPED or unicodedata.category(ch)[0] in "CZ" else ch
        for ch in unicodedata.normalize("NFC", text)
    ]
    cleaned = " ".join("".join(kept).split())[:MAX_NOTE_CHARS].strip()
    return cleaned or None
