"""The check_beat prompt tells the model how to judge a change of view (F4, ``check-beat-v4``)."""

from __future__ import annotations

from app.check_beat.prompt import PROMPT_VERSION, build_system_prompt


def _view_changed_definition() -> str:
    text = " ".join(build_system_prompt().split())
    start = text.index("- view_changed:")
    end = text.index("- same_object_as_compare:")
    return text[start:end]


def test_the_prompt_version_moved_on() -> None:
    assert PROMPT_VERSION == "check-beat-v4"


def test_true_when_the_perspective_differs_clearly() -> None:
    definition = _view_changed_definition()
    assert 'true when the perspective of the unit clearly differs from "compare"' in definition
    for sign in ("ellipse", "more of the body", "base", "inside", "lifted or tilted"):
        assert sign in definition


def test_null_when_unsure_especially_for_a_round_item_turned_about_its_vertical_axis() -> None:
    definition = _view_changed_definition()
    assert "null when you are not sure" in definition
    assert "round" in definition and "vertical axis" in definition


def test_false_only_when_the_frame_is_clearly_the_same_view() -> None:
    definition = _view_changed_definition()
    assert "false only when" in definition
    assert "same perspective" in definition and "same layout" in definition
