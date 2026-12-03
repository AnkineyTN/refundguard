"""assess() with an extra beat (P1, A7a2): four beats, the image slot ``extra`` and the rules over every beat."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from app.assess import SCORING_VERSION
from app.assess.scoring import WEIGHTS_PCT
from app.schemas.generated import (
    AiErrorCode,
    HardRuleCode,
    ImageSlot,
    SignalKey,
    SignalStatus,
    Verdict,
    VerdictLabel,
)
from tests.assess.helpers import (
    Mutation,
    StubReader,
    beat_of,
    fail_beat,
    make_input,
    observations,
    observed,
    run_assess,
    schema_errors,
)

EXTRA_INSTRUCTION = "Dùng ngón trỏ chỉ thẳng vào miệng bình từ phía trên, giữ máy gần cho rõ nét."


def add_extra_beat(**changes: Any) -> Mutation:
    """A fourth beat, ``role: extra``, copied from the passing closeup beat; ``changes`` replace its fields."""

    def mutate(raw: dict[str, Any]) -> None:
        beat = copy.deepcopy(beat_of(raw, "closeup"))
        beat |= {"index": 4, "role": "extra", "template_id": "extra_claim_point"}
        for attempt in beat["attempts"]:
            attempt["frame_keys"] = [key.replace("/b2-", "/b4-") for key in attempt["frame_keys"]]
            attempt["instruction_vi"] = EXTRA_INSTRUCTION
            attempt["params"] = {"point_from": "top"}
        beat |= changes
        raw["beats"].append(beat)

    return mutate


def verdict_of(*mutations: Mutation) -> tuple[Verdict, Any, StubReader]:
    return run_assess(make_input(*mutations), observations())


def status_of(verdict: Verdict, key: SignalKey) -> SignalStatus:
    return next(signal.status for signal in verdict.signals if signal.key is key)


def test_the_extra_image_is_in_the_evidence_and_in_the_prompt() -> None:
    verdict, client, reader = verdict_of(add_extra_beat())
    slots = [image.slot for image in verdict.evidence_images]
    assert slots[:4] == [ImageSlot.overview, ImageSlot.closeup, ImageSlot.rotate, ImageSlot.extra]
    extra = next(image for image in verdict.evidence_images if image.slot is ImageSlot.extra)
    assert extra.s3_key.endswith("/b4-a1-f2.jpg")  # best_frame_index of the check is 2
    assert extra.s3_key in reader.reads
    call = client.calls[0]
    assert "Image 4: extra" in call.user_text
    assert EXTRA_INSTRUCTION in call.user_text
    assert len(call.images) == len(verdict.evidence_images)
    assert schema_errors(verdict) == []


@pytest.mark.parametrize("index", [0, 1])
def test_the_extra_image_follows_the_best_frame_of_its_check(index: int) -> None:
    def best_frame(raw: dict[str, Any]) -> None:
        extra = beat_of(raw, "extra")
        extra["attempts"][0]["check"]["best_frame_index"] = index

    verdict, _client, _reader = verdict_of(add_extra_beat(), best_frame)
    extra = next(image for image in verdict.evidence_images if image.slot is ImageSlot.extra)
    assert extra.s3_key.endswith(f"/b4-a1-f{index}.jpg")


def test_the_prompt_tells_the_model_what_the_extra_photo_is() -> None:
    _verdict, client, _reader = verdict_of(add_extra_beat())
    assert client.calls[0].system is not None
    assert "extra" in client.calls[0].system


def test_four_beats_give_the_same_score_and_version_when_all_pass() -> None:
    plain, _c, _r = verdict_of()
    with_extra, _c2, _r2 = verdict_of(add_extra_beat())
    assert with_extra.scoring_version == plain.scoring_version == SCORING_VERSION == "scoring-v6"
    assert with_extra.trust_score == plain.trust_score
    assert [s.weight_pct for s in with_extra.signals] == [WEIGHTS_PCT[s.key] for s in with_extra.signals]
    assert status_of(with_extra, SignalKey.challenge_compliance) is SignalStatus.pass_
    assert with_extra.label is VerdictLabel.trusted
    assert with_extra.hard_rules == []


def test_an_extra_beat_that_fails_both_attempts_is_a_failed_challenge() -> None:
    verdict, _client, _reader = verdict_of(add_extra_beat(), fail_beat("extra"))
    assert status_of(verdict, SignalKey.challenge_compliance) is SignalStatus.fail
    assert [rule.code for rule in verdict.hard_rules] == [HardRuleCode.challenge_failed]
    assert verdict.label is not VerdictLabel.trusted
    assert verdict.label is VerdictLabel.need_more_evidence
    assert "4" in next(s for s in verdict.signals if s.key is SignalKey.challenge_compliance).explanation_vi
    assert schema_errors(verdict) == []


def test_an_extra_beat_that_runs_out_of_time_twice_is_failed_and_unclear_on_integrity() -> None:
    verdict, _client, _reader = verdict_of(add_extra_beat(), fail_beat("extra", "late"))
    assert HardRuleCode.challenge_failed in [rule.code for rule in verdict.hard_rules]
    assert verdict.label is not VerdictLabel.trusted
    # the late rotate attempt of the example plus two late extra attempts
    assert status_of(verdict, SignalKey.capture_integrity) is SignalStatus.unclear
    assert not any(image.slot is ImageSlot.extra for image in verdict.evidence_images)  # no frame was captured


def test_an_extra_beat_that_passes_on_the_retake_is_a_pass() -> None:
    def retake(raw: dict[str, Any]) -> None:
        extra = beat_of(raw, "extra")
        first = extra["attempts"][0]
        second = copy.deepcopy(first)
        second["attempt"] = 2
        second["frame_keys"] = [key.replace("-a1-", "-a2-") for key in first["frame_keys"]]
        first["outcome"] = "late"
        first["frame_keys"] = []
        first["check"] = None
        first["capture_meta"] = None
        first["completed_at"] = None
        extra["attempts"].append(second)

    verdict, _client, _reader = verdict_of(add_extra_beat(), retake)
    assert status_of(verdict, SignalKey.challenge_compliance) is SignalStatus.pass_
    assert verdict.hard_rules == []
    explanation = next(s for s in verdict.signals if s.key is SignalKey.challenge_compliance).explanation_vi
    assert "Nhịp 1, 3, 4 đạt ở lần chụp lại" in explanation  # beats 1 and 3 of the example passed on a retake too


def test_the_integrity_signal_reads_the_attempt_of_the_extra_beat() -> None:
    def virtual(raw: dict[str, Any]) -> None:
        beat_of(raw, "extra")["attempts"][0]["capture_meta"]["camera_label"] = "OBS Virtual Camera"

    verdict, _client, _reader = verdict_of(add_extra_beat(), virtual)
    assert HardRuleCode.virtual_camera in [rule.code for rule in verdict.hard_rules]
    assert status_of(verdict, SignalKey.capture_integrity) is SignalStatus.fail
    assert verdict.label is VerdictLabel.suspected_fake

    def hidden(raw: dict[str, Any]) -> None:
        beat_of(raw, "extra")["attempts"][0]["capture_meta"]["hidden_count"] = 2

    verdict, _client, _reader = verdict_of(add_extra_beat(), hidden)
    assert status_of(verdict, SignalKey.capture_integrity) is SignalStatus.unclear


def test_one_hidden_page_in_the_extra_attempt_alone_is_not_unclear() -> None:
    def hidden_once(raw: dict[str, Any]) -> None:
        beat_of(raw, "extra")["attempts"][0]["capture_meta"]["hidden_count"] = 1

    verdict, _client, _reader = verdict_of(add_extra_beat(), hidden_once)
    assert status_of(verdict, SignalKey.capture_integrity) is SignalStatus.pass_


def test_two_beats_with_the_role_extra_are_bad_input() -> None:
    from app.assess import AssessError

    def as_extra(raw: dict[str, Any]) -> None:
        beat_of(raw, "rotate")["role"] = "extra"

    with pytest.raises(AssessError) as raised:
        run_assess(make_input(add_extra_beat(), as_extra))
    assert raised.value.code is AiErrorCode.bad_input


# F11: a failed claim_match is suspected_fake only after the extra beat ---------------------------------------------


def test_f11_a_failed_claim_match_after_the_extra_beat_is_suspected_fake() -> None:
    """The whole-complaint case: the extra beat is on the item and the model still does not see the damage."""
    contradicted = observations(claim_match=observed("no", "Miệng bình nguyên vẹn.", [("closeup", "B1")]))
    verdict, _, _ = run_assess(make_input(add_extra_beat()), contradicted)
    assert status_of(verdict, SignalKey.claim_match) is SignalStatus.fail
    assert verdict.hard_rules == []
    assert verdict.label is VerdictLabel.suspected_fake
    assert verdict.suggested_action.value == "human_review"
    assert schema_errors(verdict) == []


def test_f11_a_failed_extra_beat_challenge_keeps_the_failed_claim_at_need_more_evidence() -> None:
    contradicted = observations(claim_match=observed("no", "Miệng bình nguyên vẹn.", [("closeup", "B1")]))
    verdict, _, _ = run_assess(make_input(add_extra_beat(), fail_beat("extra")), contradicted)
    assert [rule.code for rule in verdict.hard_rules] == [HardRuleCode.challenge_failed]
    assert verdict.label is VerdictLabel.need_more_evidence
