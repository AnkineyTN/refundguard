"""The outcome rules of every role, as a table (docs/contracts/ai.md section 5)."""

from __future__ import annotations

from typing import Any

import pytest

from app.check_beat.hints import HINT_VI
from tests.check_beat.helpers import assert_valid, item, make_input, passing, run_check

# (id, role, input overrides, observation overrides, outcome, hint_code)
CASES: list[tuple[str, str, dict[str, Any], dict[str, Any], str, str | None]] = [
    # overview
    ("overview_pass", "overview", {}, {}, "pass", None),
    (
        "overview_four_items_pass",
        "overview",
        {"items": [item(n, item_label=f"Cup ({n}/4)") for n in range(1, 5)]},
        {},
        "pass",
        None,
    ),
    ("overview_missing_item", "overview", {}, {"product_visible": False}, "fail", "product_not_visible"),
    ("overview_cut_by_edge", "overview", {}, {"whole_product_visible": False}, "fail", "whole_product_not_visible"),
    ("overview_no_hand", "overview", {}, {"hand_visible": False}, "fail", "hand_not_visible"),
    ("overview_fingers_wrong", "overview", {}, {"finger_count": 2}, "fail", "finger_count_mismatch"),
    ("overview_side_wrong", "overview", {}, {"hand_side": "right"}, "fail", "wrong_hand_side"),
    ("overview_fingers_unknown", "overview", {}, {"finger_count": None}, "unclear", "finger_count_mismatch"),
    ("overview_side_unknown", "overview", {}, {"hand_side": None}, "unclear", "wrong_hand_side"),
    ("overview_whole_unknown", "overview", {}, {"whole_product_visible": None}, "unclear", "whole_product_not_visible"),
    (
        "overview_code_ok",
        "overview",
        {"params": {"fingers": 3, "hand_side": "left", "code": "482"}},
        {"code_read": "482"},
        "pass",
        None,
    ),
    (
        "overview_code_with_spaces",
        "overview",
        {"params": {"fingers": 3, "hand_side": "left", "code": "482"}},
        {"code_read": "4 8 2"},
        "pass",
        None,
    ),
    (
        "overview_code_wrong",
        "overview",
        {"params": {"fingers": 3, "hand_side": "left", "code": "482"}},
        {"code_read": "483"},
        "fail",
        "code_mismatch",
    ),
    (
        "overview_code_unread",
        "overview",
        {"params": {"fingers": 3, "hand_side": "left", "code": "482"}},
        {"code_read": None},
        "unclear",
        "code_unreadable",
    ),
    (
        "overview_code_not_asked_is_ignored",
        "overview",
        {},
        {"code_read": "999"},
        "pass",
        None,
    ),
    ("overview_screen", "overview", {}, {"screen_or_print_visible": True}, "fail", "screen_detected"),
    # closeup (damage)
    ("closeup_pass", "closeup", {}, {}, "pass", None),
    ("closeup_no_product", "closeup", {}, {"product_visible": False}, "fail", "product_not_visible"),
    ("closeup_no_hand", "closeup", {}, {"hand_visible": False}, "fail", "hand_not_visible"),
    ("closeup_direction_wrong", "closeup", {}, {"pointing_from": "left"}, "fail", "wrong_point_direction"),
    ("closeup_direction_unknown", "closeup", {}, {"pointing_from": None}, "unclear", "wrong_point_direction"),
    ("closeup_not_pointing", "closeup", {}, {"points_at_damage": False}, "fail", "not_pointing"),
    ("closeup_pointing_unknown", "closeup", {}, {"points_at_damage": None}, "unclear", "not_pointing"),
    ("closeup_damage_hidden", "closeup", {}, {"damage_visible": False}, "fail", "damage_not_visible"),
    ("closeup_damage_unknown", "closeup", {}, {"damage_visible": None}, "unclear", "damage_not_visible"),
    ("closeup_other_object", "closeup", {}, {"same_object_as_compare": False}, "fail", "different_object"),
    ("closeup_same_object_unknown_is_ok", "closeup", {}, {"same_object_as_compare": None}, "pass", None),
    ("closeup_screen", "closeup", {}, {"screen_or_print_visible": True}, "fail", "screen_detected"),
    # closeup (size label)
    (
        "size_label_pass",
        "closeup",
        {"template_id": "size_label"},
        {"points_at_damage": False, "label_text": "M"},
        "pass",
        None,
    ),
    (
        "size_label_unread",
        "closeup",
        {"template_id": "size_label"},
        {"label_text": None},
        "unclear",
        "label_not_visible",
    ),
    (
        "size_label_blank",
        "closeup",
        {"template_id": "size_label"},
        {"label_text": "  "},
        "unclear",
        "label_not_visible",
    ),
    (
        "size_label_wrong_direction",
        "closeup",
        {"template_id": "size_label"},
        {"label_text": "M", "pointing_from": "right"},
        "fail",
        "wrong_point_direction",
    ),
    # rotate
    ("rotate_pass", "rotate", {}, {}, "pass", None),
    ("rotate_no_product", "rotate", {}, {"product_visible": False}, "fail", "product_not_visible"),
    ("rotate_not_changed", "rotate", {}, {"view_changed": False}, "fail", "view_not_changed"),
    ("rotate_changed_unknown", "rotate", {}, {"view_changed": None}, "unclear", "view_not_changed"),
    ("rotate_wrong_way", "rotate", {}, {"rotation": "left"}, "fail", "wrong_rotation"),
    ("rotate_way_unknown", "rotate", {}, {"rotation": None}, "unclear", "wrong_rotation"),
    ("rotate_other_object", "rotate", {}, {"same_object_as_compare": False}, "fail", "different_object"),
    ("rotate_screen", "rotate", {}, {"screen_or_print_visible": True}, "fail", "screen_detected"),
    # quality (any role)
    ("all_blurry", "closeup", {}, {"frame_quality": ["blurry", "blurry"]}, "unclear", "blurry"),
    ("all_dark", "overview", {}, {"frame_quality": ["dark", "dark"]}, "unclear", "dark"),
    ("all_too_far", "rotate", {}, {"frame_quality": ["too_far", "too_far"]}, "unclear", "too_far"),
    ("all_obstructed", "closeup", {}, {"frame_quality": ["obstructed", "obstructed"]}, "unclear", "obstructed"),
    ("mixed_bad_quality_hint_of_first", "closeup", {}, {"frame_quality": ["dark", "blurry"]}, "unclear", "dark"),
    ("one_blurry_frame_still_judged", "closeup", {}, {"frame_quality": ["blurry", "ok"]}, "pass", None),
    (
        "bad_quality_beats_screen",
        "closeup",
        {},
        {"frame_quality": ["blurry", "blurry"], "screen_or_print_visible": True},
        "unclear",
        "blurry",
    ),
    (
        "a_fail_wins_over_an_unclear",
        "overview",
        {},
        {"finger_count": None, "hand_side": "right"},
        "fail",
        "wrong_hand_side",
    ),
]


@pytest.mark.parametrize(
    ("role", "input_overrides", "observation_overrides", "outcome", "hint_code"),
    [case[1:] for case in CASES],
    ids=[case[0] for case in CASES],
)
def test_outcome_table(
    role: str,
    input_overrides: dict[str, Any],
    observation_overrides: dict[str, Any],
    outcome: str,
    hint_code: str | None,
) -> None:
    beat_input = make_input(role, **input_overrides)
    result, _client, _frames = run_check(beat_input, passing(role, **observation_overrides))
    assert result.outcome.value == outcome
    assert (result.hint_code.value if result.hint_code else None) == hint_code
    if hint_code is None:
        assert result.hint_vi is None
    else:
        assert result.hint_code is not None
        assert result.hint_vi == HINT_VI[result.hint_code]
    assert_valid(result)


def test_overview_with_four_items_misses_one() -> None:
    items = [
        {
            "item_id": f"i{n}",
            "product_name": "Cốc sứ trắng",
            "item_label": f"Cốc sứ trắng (món {n}/4)",
            "group": "physical_damage",
            "wrong_item_kind": None,
            "damage_location_vi": "miệng cốc",
        }
        for n in range(1, 5)
    ]
    beat_input = make_input("overview", items=items)
    result, client, _frames = run_check(beat_input, passing("overview", product_visible=False))
    assert result.outcome.value == "fail"
    assert result.hint_code is not None and result.hint_code.value == "product_not_visible"
    prompt = client.calls[0].user_text
    assert all(f'item_id="i{n}"' in prompt for n in range(1, 5))
    assert_valid(result)


def test_two_units_of_one_product_are_two_objects_in_the_prompt() -> None:
    result, client, _frames = run_check(make_input("overview"), passing("overview"))
    assert result.outcome.value == "pass"
    prompt = client.calls[0].user_text
    assert "Cốc sứ trắng (món 1/2)" in prompt and "Cốc sứ trắng (món 2/2)" in prompt
    assert "separate objects" in client.calls[0].system
