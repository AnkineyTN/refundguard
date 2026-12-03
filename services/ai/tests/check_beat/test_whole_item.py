"""The close-up of a whole-item complaint checks the finger's direction, not a spot (F10)."""

from __future__ import annotations

from typing import Any

import pytest

from app.check_beat import PROMPT_VERSION
from app.check_beat.hints import hint_text
from app.check_beat.prompt import build_system_prompt
from app.schemas.generated import BeatCheckInput, BeatCheckOutcome, HintCode
from tests.check_beat.helpers import COMPARE_KEY, REQUEST_ID, assert_valid, frame_key, item, passing, run_check
from tests.check_beat.test_extra import make_extra, passing_extra

COLOUR_ITEM = item(
    1,
    product_name="Bút highlight",
    item_label="Bút highlight",
    group="wrong_item",
    wrong_item_kind="color",
    damage_location_vi=None,
)
WHOLE_ITEM = "closeup_whole_item_color"


def whole_item_input(template_id: str = WHOLE_ITEM, **overrides: Any) -> BeatCheckInput:
    data: dict[str, Any] = {
        "request_id": REQUEST_ID,
        "beat_index": 2,
        "role": "closeup",
        "attempt": 1,
        "template_id": template_id,
        "params": {"point_from": "top"},
        "instruction_vi": "Đưa máy lại gần Bút highlight, đặt đầu ngón trỏ sát cạnh sản phẩm từ mép trên khung hình.",
        "items": [COLOUR_ITEM],
        "frame_keys": [frame_key(2, n) for n in range(3)],
        "compare_frame_key": COMPARE_KEY,
    }
    return BeatCheckInput.model_validate(data | overrides)


def whole_item_seen(**overrides: Any) -> dict[str, Any]:
    """The case of the buyer on prod: the finger is right, but there is no spot, so nothing points at one."""
    return passing("closeup") | {"points_at_damage": False, "damage_visible": None, "damage_location": None} | overrides


@pytest.mark.parametrize("points", [False, None])
def test_a_colour_complaint_with_the_finger_from_the_right_edge_passes(points: bool | None) -> None:
    result, _client, _frames = run_check(whole_item_input(), whole_item_seen(points_at_damage=points))
    assert result.outcome is BeatCheckOutcome.pass_
    assert result.hint_code is None
    assert_valid(result)


@pytest.mark.parametrize("template_id", ["closeup_whole_item", WHOLE_ITEM])
def test_both_whole_item_templates_pass_without_a_spot(template_id: str) -> None:
    result, _client, _frames = run_check(whole_item_input(template_id), whole_item_seen(damage_visible=False))
    assert result.outcome is BeatCheckOutcome.pass_


def test_the_wrong_direction_still_fails() -> None:
    result, _client, _frames = run_check(whole_item_input(), whole_item_seen(pointing_from="left"))
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.wrong_point_direction


def test_no_direction_seen_is_unclear_with_the_direction_hint() -> None:
    result, _client, _frames = run_check(whole_item_input(), whole_item_seen(pointing_from=None))
    assert result.outcome is BeatCheckOutcome.unclear
    assert result.hint_code is HintCode.wrong_point_direction


@pytest.mark.parametrize(
    ("changes", "hint"),
    [
        ({"product_visible": False}, HintCode.product_not_visible),
        ({"hand_visible": False}, HintCode.hand_not_visible),
        ({"same_object_as_compare": False}, HintCode.different_object),
    ],
)
def test_the_other_checks_still_apply(changes: dict[str, Any], hint: HintCode) -> None:
    result, _client, _frames = run_check(whole_item_input(), whole_item_seen(**changes))
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is hint


def test_a_damage_closeup_with_a_spot_still_needs_the_finger_on_it() -> None:
    beat_input = whole_item_input("closeup_point", items=[item(1)])
    result, _client, _frames = run_check(beat_input, passing("closeup", points_at_damage=False))
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.not_pointing


def test_a_damage_closeup_with_a_spot_still_needs_the_spot_visible() -> None:
    beat_input = whole_item_input("closeup_point", items=[item(1)])
    result, _client, _frames = run_check(beat_input, passing("closeup", damage_visible=False))
    assert result.hint_code is HintCode.damage_not_visible


# the extra beat with a direction ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "whole_item",
    [
        item(1, group="wrong_item", wrong_item_kind="color", damage_location_vi=None),
        item(1, group="wrong_item", wrong_item_kind="model", damage_location_vi="logo"),
        item(1, group="physical_damage", wrong_item_kind=None, damage_location_vi=None),
        item(1, group="physical_damage", wrong_item_kind=None, damage_location_vi="  "),
    ],
    ids=["colour", "model", "no-spot", "blank-spot"],
)
def test_an_extra_beat_for_a_whole_item_does_not_ask_for_a_spot(whole_item: dict[str, Any]) -> None:
    observed = passing_extra("extra_claim_point", points_at_damage=False, damage_visible=None)
    result, _client, _frames = run_check(make_extra("extra_claim_point", items=[whole_item]), observed)
    assert result.outcome is BeatCheckOutcome.pass_


def test_an_extra_beat_for_a_whole_item_keeps_the_direction_check() -> None:
    whole_item = item(1, group="wrong_item", wrong_item_kind="color", damage_location_vi=None)
    observed = passing_extra("extra_claim_point", pointing_from="right", points_at_damage=False)
    result, _client, _frames = run_check(make_extra("extra_claim_point", items=[whole_item]), observed)
    assert result.hint_code is HintCode.wrong_point_direction


def test_an_extra_beat_for_a_spot_keeps_asking_for_it() -> None:
    observed = passing_extra("extra_claim_point", points_at_damage=False)
    result, _client, _frames = run_check(make_extra("extra_claim_point"), observed)
    assert result.hint_code is HintCode.not_pointing


# words ----------------------------------------------------------------------------------------------------------


def test_the_prompt_is_v4_and_defines_the_direction_by_the_edge_of_the_image() -> None:
    prompt = build_system_prompt()
    assert PROMPT_VERSION == "check-beat-v4"
    assert "the finger enters from the top edge of the image" in prompt
    assert "from the left edge of the image" in prompt
    assert "from the right edge of the image" in prompt
    assert "from above" not in prompt


def test_the_direction_hint_names_the_frame_edge() -> None:
    assert hint_text(HintCode.wrong_point_direction) == (
        "Hướng chỉ chưa đúng. Hãy đưa ngón trỏ vào từ đúng mép khung hình theo hướng dẫn."
    )
