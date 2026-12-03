"""check_beat() for an extra beat (P1, A7a2): the rules follow the random params of the template."""

from __future__ import annotations

from typing import Any

import pytest

from app.challenge.catalog import load_catalog
from app.check_beat import BeatCheckError, check_beat
from app.llm.fake import FakeJSON
from app.schemas.generated import AiErrorCode, BeatCheckInput, BeatCheckOutcome, HintCode
from tests.check_beat.helpers import (
    COMPARE_KEY,
    REQUEST_ID,
    assert_valid,
    frame_key,
    frames_for,
    item,
    passing,
    run_check,
    runner_for,
)

INSTRUCTION = "Thực hiện nhịp bổ sung theo hướng dẫn."

PARAMS: dict[str, dict[str, Any]] = {
    "extra_same_object": {"fingers": 3, "hand_side": "left"},
    "extra_damage_angle": {"rotate": "right"},
    "extra_reference_view": {"fingers": 2, "hand_side": "right"},
    "extra_claim_point": {"point_from": "top"},
}


def make_extra(template_id: str = "extra_claim_point", /, **overrides: Any) -> BeatCheckInput:
    data: dict[str, Any] = {
        "request_id": REQUEST_ID,
        "beat_index": 4,
        "role": "extra",
        "attempt": 1,
        "template_id": template_id,
        "params": PARAMS[template_id],
        "instruction_vi": INSTRUCTION,
        "items": [item(1)],
        "frame_keys": [frame_key(4, n) for n in range(3)],
        "compare_frame_key": COMPARE_KEY,
    }
    return BeatCheckInput.model_validate(data | overrides)


def passing_extra(template_id: str, **overrides: Any) -> dict[str, Any]:
    """Observations that pass ``make_extra(template_id)``."""
    base = passing("closeup") | {
        "hand_visible": None,
        "finger_count": None,
        "pointing_from": None,
        "points_at_damage": None,
        "damage_visible": None,
        "damage_location": None,
    }
    params = PARAMS[template_id]
    if "fingers" in params:
        base |= {"hand_visible": True, "finger_count": params["fingers"], "hand_side": params["hand_side"]}
    if template_id == "extra_same_object":
        base |= {"whole_product_visible": True, "damage_visible": True, "damage_location": "miệng cốc"}
    if "rotate" in params:
        base |= {"view_changed": True, "rotation": params["rotate"]}
    if "point_from" in params:
        base |= {
            "hand_visible": True,
            "finger_count": 1,
            "pointing_from": params["point_from"],
            "points_at_damage": True,
            "damage_visible": True,
            "damage_location": "miệng cốc",
        }
    return base | overrides


@pytest.mark.parametrize("template_id", sorted(PARAMS))
def test_a_matching_attempt_passes(template_id: str) -> None:
    beat_input = make_extra(template_id)
    result, client, frames = run_check(beat_input, passing_extra(template_id))
    assert result.outcome is BeatCheckOutcome.pass_
    assert result.hint_code is None
    assert_valid(result)
    must_see = next(t.must_see_en for t in load_catalog().templates if t.id == template_id)
    assert must_see in client.calls[0].user_text
    assert 'role="extra"' in client.calls[0].user_text
    assert frames.reads == [frame_key(4, 1), frame_key(4, 2), COMPARE_KEY]


# one failing case per rule: (template, overrides of the observations, hint) ---------------------------------------

FAILURES = [
    ("extra_same_object", {"product_visible": False}, HintCode.product_not_visible),
    ("extra_same_object", {"hand_visible": False, "finger_count": None, "hand_side": None}, HintCode.hand_not_visible),
    ("extra_same_object", {"finger_count": 5}, HintCode.finger_count_mismatch),
    ("extra_same_object", {"hand_side": "right"}, HintCode.wrong_hand_side),
    ("extra_same_object", {"same_object_as_compare": False}, HintCode.different_object),
    ("extra_same_object", {"whole_product_visible": False}, HintCode.whole_product_not_visible),
    ("extra_same_object", {"damage_visible": False}, HintCode.damage_not_visible),
    ("extra_damage_angle", {"view_changed": False}, HintCode.view_not_changed),
    ("extra_damage_angle", {"rotation": "left"}, HintCode.wrong_rotation),
    ("extra_damage_angle", {"same_object_as_compare": False}, HintCode.different_object),
    ("extra_reference_view", {"finger_count": 4}, HintCode.finger_count_mismatch),
    ("extra_reference_view", {"hand_side": "left"}, HintCode.wrong_hand_side),
    ("extra_claim_point", {"points_at_damage": False}, HintCode.not_pointing),
    ("extra_claim_point", {"pointing_from": "left"}, HintCode.wrong_point_direction),
    ("extra_claim_point", {"damage_visible": False}, HintCode.damage_not_visible),
    ("extra_claim_point", {"hand_visible": False}, HintCode.hand_not_visible),
    ("extra_claim_point", {"screen_or_print_visible": True}, HintCode.screen_detected),
]


@pytest.mark.parametrize(
    ("template_id", "changes", "hint"),
    FAILURES,
    ids=[f"{t}-{h.value}" for t, _c, h in FAILURES],
)
def test_each_rule_fails_with_its_own_hint(template_id: str, changes: dict[str, Any], hint: HintCode) -> None:
    result, _client, _frames = run_check(make_extra(template_id), passing_extra(template_id, **changes))
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is hint
    assert result.hint_vi
    assert_valid(result)


def test_an_unseen_check_is_unclear_not_failed() -> None:
    result, _client, _frames = run_check(
        make_extra("extra_same_object"), passing_extra("extra_same_object", finger_count=None)
    )
    assert result.outcome is BeatCheckOutcome.unclear
    assert result.hint_code is HintCode.finger_count_mismatch


@pytest.mark.parametrize("rotation", ["right", None])
def test_an_unsure_view_change_is_unclear_for_an_extra_beat_never_fail(rotation: str | None) -> None:
    # a round plain item turned about its vertical axis: the model answers null, which must not cost the buyer
    observations = passing_extra("extra_damage_angle", view_changed=None, rotation=rotation)
    result, _c, _f = run_check(make_extra("extra_damage_angle"), observations)
    assert result.outcome is BeatCheckOutcome.unclear
    assert result.hint_code is HintCode.view_not_changed
    assert_valid(result)


def test_a_clear_no_on_the_view_change_still_fails_an_extra_beat() -> None:
    result, _c, _f = run_check(
        make_extra("extra_damage_angle"), passing_extra("extra_damage_angle", view_changed=False)
    )
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.view_not_changed


def test_a_different_object_only_fails_on_an_explicit_no() -> None:
    result, _c, _f = run_check(
        make_extra("extra_damage_angle"), passing_extra("extra_damage_angle", same_object_as_compare=None)
    )
    assert result.outcome is BeatCheckOutcome.pass_


def test_rules_that_belong_to_other_params_are_not_applied() -> None:
    # extra_damage_angle draws only "rotate": no hand and no pointing is asked for
    observations = passing_extra("extra_damage_angle", hand_visible=False, finger_count=None, points_at_damage=False)
    result, _c, _f = run_check(make_extra("extra_damage_angle"), observations)
    assert result.outcome is BeatCheckOutcome.pass_
    # extra_claim_point draws only "point_from": no finger count, no rotation
    observations = passing_extra("extra_claim_point", finger_count=5, view_changed=False, rotation="left")
    result, _c, _f = run_check(make_extra("extra_claim_point"), observations)
    assert result.outcome is BeatCheckOutcome.pass_


def test_neither_damage_nor_a_spot_is_asked_for_a_wrong_item_but_the_direction_still_is() -> None:
    wrong_item = item(1, group="wrong_item", wrong_item_kind="color", damage_location_vi=None)
    beat_input = make_extra("extra_claim_point", items=[wrong_item])
    result, _c, _f = run_check(beat_input, passing_extra("extra_claim_point", damage_visible=False))
    assert result.outcome is BeatCheckOutcome.pass_
    result, _c, _f = run_check(beat_input, passing_extra("extra_claim_point", points_at_damage=False))
    assert result.outcome is BeatCheckOutcome.pass_
    result, _c, _f = run_check(beat_input, passing_extra("extra_claim_point", pointing_from="left"))
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.wrong_point_direction


def test_a_physical_damage_item_needs_the_damage_to_be_visible() -> None:
    result, _c, _f = run_check(make_extra("extra_claim_point"), passing_extra("extra_claim_point", damage_visible=None))
    assert result.outcome is BeatCheckOutcome.unclear
    assert result.hint_code is HintCode.damage_not_visible


def test_the_same_object_shot_needs_the_whole_item() -> None:
    observations = passing_extra("extra_same_object", whole_product_visible=False)
    result, _c, _f = run_check(make_extra("extra_same_object"), observations)
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.whole_product_not_visible
    unseen = passing_extra("extra_same_object", whole_product_visible=None)
    result, _c, _f = run_check(make_extra("extra_same_object"), unseen)
    assert result.outcome is BeatCheckOutcome.unclear
    assert result.hint_code is HintCode.whole_product_not_visible


def test_the_same_object_shot_needs_the_damage_of_a_group_a_item() -> None:
    result, _c, _f = run_check(
        make_extra("extra_same_object"), passing_extra("extra_same_object", damage_visible=False)
    )
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.damage_not_visible


def test_the_same_object_shot_does_not_ask_a_group_b_item_for_damage() -> None:
    wrong_item = item(1, group="wrong_item", wrong_item_kind="color", damage_location_vi=None)
    beat_input = make_extra("extra_same_object", items=[wrong_item])
    observations = passing_extra("extra_same_object", damage_visible=False, damage_location=None)
    result, _c, _f = run_check(beat_input, observations)
    assert result.outcome is BeatCheckOutcome.pass_
    result, _c, _f = run_check(beat_input, passing_extra("extra_same_object", whole_product_visible=False))
    assert result.outcome is BeatCheckOutcome.fail
    assert result.hint_code is HintCode.whole_product_not_visible


def test_the_whole_item_is_only_asked_by_the_same_object_template() -> None:
    observations = passing_extra("extra_reference_view", whole_product_visible=False, damage_visible=False)
    result, _c, _f = run_check(make_extra("extra_reference_view"), observations)
    assert result.outcome is BeatCheckOutcome.pass_


def test_the_must_see_of_the_same_object_shot_names_what_the_code_checks() -> None:
    must_see = next(t.must_see_en for t in load_catalog().templates if t.id == "extra_same_object")
    assert "whole item is inside the frame" in must_see
    assert "damaged spot" in must_see
    assert "reference photo" not in must_see


def test_blurry_frames_are_unclear_before_the_rules() -> None:
    observations = passing_extra("extra_same_object", frame_quality=["blurry", "dark"], finger_count=5)
    result, _c, _f = run_check(make_extra("extra_same_object"), observations)
    assert result.outcome is BeatCheckOutcome.unclear
    assert result.hint_code is HintCode.blurry


# input errors -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {"fingers": 3}},  # extra_same_object also draws hand_side
        {"params": {}},
        {"items": [item(1), item(2)]},  # one item only
        {"template_id": "closeup_point"},  # a template of another role
        {"template_id": "no_such_template"},
    ],
)
def test_input_that_does_not_fit_an_extra_beat_is_bad_input(overrides: dict[str, Any]) -> None:
    beat_input = make_extra("extra_same_object", **overrides)
    runner, client = runner_for(FakeJSON(passing_extra("extra_same_object")))
    with pytest.raises(BeatCheckError) as raised:
        check_beat(beat_input, runner, images=frames_for(beat_input))
    assert raised.value.code is AiErrorCode.bad_input
    assert client.calls == []


def test_a_second_attempt_is_checked_like_the_first() -> None:
    beat_input = make_extra("extra_claim_point", attempt=2, params={"point_from": "left"})
    result, _c, _f = run_check(beat_input, passing_extra("extra_claim_point", pointing_from="left"))
    assert result.outcome is BeatCheckOutcome.pass_
