"""Two units of one product in a request: sibling frames and the hard rule ``duplicate_unit``."""

from __future__ import annotations

import base64
import io
from typing import Any

import pytest
from PIL import Image

from app.assess.observations import AssessObservations
from app.schemas.generated import HardRuleCode, ImageSlot, VerdictLabel
from tests.assess.helpers import make_input, observations, observed, run_assess, schema_errors, set_fields

SIBLINGS = ["frames/sib/i2/closeup.jpg", "frames/sib/i3/closeup.jpg"]


def with_siblings(keys: list[str] = SIBLINGS) -> Any:
    return set_fields(sibling_closeup_keys=keys)


def sibling_obs(answer: str) -> dict[str, Any]:
    return observations(same_unit_as_sibling=observed(answer, "So hai ảnh cận cảnh.", [("closeup", "C2")]))


def test_a_different_unit_can_still_be_trusted() -> None:
    verdict, _, _ = run_assess(make_input(with_siblings()), sibling_obs("no"))
    assert verdict.label == VerdictLabel.trusted
    assert verdict.hard_rules == []
    assert schema_errors(verdict) == []


def test_the_same_physical_object_is_duplicate_unit_and_not_trusted() -> None:
    verdict, _, _ = run_assess(make_input(with_siblings()), sibling_obs("yes"))
    assert [r.code for r in verdict.hard_rules] == [HardRuleCode.duplicate_unit]
    assert verdict.label == VerdictLabel.need_more_evidence
    assert verdict.suggested_action.value == "request_more_evidence"
    assert schema_errors(verdict) == []


def test_duplicate_unit_does_not_change_the_score() -> None:
    clean, _, _ = run_assess(make_input(with_siblings()), sibling_obs("no"))
    duplicate, _, _ = run_assess(make_input(with_siblings()), sibling_obs("yes"))
    assert clean.trust_score == duplicate.trust_score


def test_an_unclear_answer_does_not_raise_the_rule() -> None:
    verdict, _, _ = run_assess(make_input(with_siblings()), sibling_obs("unclear"))
    assert verdict.hard_rules == []
    assert verdict.label == VerdictLabel.trusted


def test_a_yes_without_sibling_images_is_ignored() -> None:
    verdict, _, _ = run_assess(make_input(), sibling_obs("yes"))
    assert verdict.hard_rules == []
    assert verdict.label == VerdictLabel.trusted


def test_duplicate_unit_with_a_failed_challenge_keeps_both_rules_within_the_limit() -> None:
    from tests.assess.helpers import fail_beat

    verdict, _, _ = run_assess(make_input(with_siblings(), fail_beat("closeup")), sibling_obs("yes"))
    codes = [r.code for r in verdict.hard_rules]
    assert HardRuleCode.duplicate_unit in codes and HardRuleCode.challenge_failed in codes
    assert len(codes) <= 4
    assert schema_errors(verdict) == []


def test_sibling_frames_are_sent_last_with_their_names_and_a_grid() -> None:
    verdict, client, reader = run_assess(make_input(with_siblings()), sibling_obs("no"))
    slots = [e.slot for e in verdict.evidence_images]
    assert slots[-2:] == [ImageSlot.sibling_1, ImageSlot.sibling_2]
    assert [e.s3_key for e in verdict.evidence_images][-2:] == SIBLINGS
    assert len(verdict.evidence_images) <= 9
    assert reader.reads[-2:] == SIBLINGS
    call = client.calls[0]
    assert "Image 6: sibling_1" in call.user_text and "Image 7: sibling_2" in call.user_text
    assert "same_unit_as_sibling: Is the item" in call.user_text
    sent = Image.open(io.BytesIO(base64.b64decode(call.images[-1].data_b64)))
    assert sent.size == reader.size_of(SIBLINGS[1])


def test_without_siblings_the_question_is_not_asked() -> None:
    _, client, _ = run_assess(make_input())
    text = client.calls[0].user_text
    assert "sibling_1" not in text.split("Questions:")[0]
    assert "No sibling image was sent" in text


def test_the_item_label_is_in_the_data_block() -> None:
    _, client, _ = run_assess(make_input(set_fields(item_label="Bình gốm (đơn vị 2/2)")))
    assert "Bình gốm (đơn vị 2/2)" in client.calls[0].user_text


def test_the_model_output_may_carry_null_for_the_sibling_question() -> None:
    parsed = AssessObservations.model_validate(observations())
    assert parsed.same_unit_as_sibling is None


@pytest.mark.parametrize("answer", ["yes", "no", "unclear"])
def test_every_answer_gives_a_valid_verdict(answer: str) -> None:
    verdict, _, _ = run_assess(make_input(with_siblings(SIBLINGS[:1])), sibling_obs(answer))
    assert schema_errors(verdict) == []
