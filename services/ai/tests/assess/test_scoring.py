"""Scoring is a pure function: table tests for the weights, ``not_applicable`` and the label thresholds."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from app.assess.scoring import (
    NEED_MORE_EVIDENCE_MIN_SCORE,
    POINTS_PCT,
    SCORING_VERSION,
    TRUSTED_MIN_SCORE,
    WEIGHTS_PCT,
    decide_label,
    suggested_action,
    trust_score,
)
from app.schemas.generated import HardRuleCode, SignalKey, SignalStatus, SuggestedAction, VerdictLabel
from tests.assess.helpers import BUNDLE, VERDICT_VALIDATOR

P, F, U, N = SignalStatus.pass_, SignalStatus.fail, SignalStatus.unclear, SignalStatus.not_applicable
K = SignalKey


def statuses(
    challenge: SignalStatus = P,
    same: SignalStatus = P,
    damage: SignalStatus = P,
    reference: SignalStatus = P,
    claim: SignalStatus = P,
    integrity: SignalStatus = P,
) -> dict[SignalKey, SignalStatus]:
    return {
        K.challenge_compliance: challenge,
        K.same_object: same,
        K.damage_consistency: damage,
        K.reference_match: reference,
        K.claim_match: claim,
        K.capture_integrity: integrity,
    }


def test_weights_add_up_to_100_and_cover_every_signal() -> None:
    assert set(WEIGHTS_PCT) == set(SignalKey)
    assert sum(WEIGHTS_PCT.values()) == 100
    assert WEIGHTS_PCT == {
        K.challenge_compliance: 25,
        K.same_object: 15,
        K.damage_consistency: 15,
        K.reference_match: 15,
        K.claim_match: 20,
        K.capture_integrity: 10,
    }


def test_points_table() -> None:
    assert dict(POINTS_PCT) == {P: 100, U: 50, F: 0}
    assert SCORING_VERSION == "scoring-v6"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        pytest.param(statuses(), 100, id="all-pass"),
        pytest.param(statuses(F, F, F, F, F, F), 0, id="all-fail"),
        pytest.param(statuses(U, U, U, U, U, U), 50, id="all-unclear"),
        pytest.param(statuses(challenge=F), 75, id="challenge-fail-costs-25"),
        pytest.param(statuses(same=F), 85, id="same-object-fail-costs-15"),
        pytest.param(statuses(damage=F), 85, id="damage-fail-costs-15"),
        pytest.param(statuses(reference=F), 85, id="reference-fail-costs-15"),
        pytest.param(statuses(claim=F), 80, id="claim-fail-costs-20"),
        pytest.param(statuses(integrity=F), 90, id="integrity-fail-costs-10"),
        pytest.param(statuses(reference=U), 93, id="unclear-halves-the-weight-and-rounds-half-up (92.5)"),
        pytest.param(statuses(claim=U), 90, id="claim-unclear-costs-10"),
        pytest.param(statuses(damage=N), 100, id="not-applicable-leaves-the-score-alone"),
        pytest.param(statuses(damage=N, reference=F), 82, id="not-applicable-rescales (70/85)"),
        pytest.param(statuses(damage=N, same=N, reference=N), 100, id="three-not-applicable"),
        pytest.param(
            statuses(damage=N, same=N, reference=N, challenge=F, claim=U), 36, id="mixed: (0+50*20+100*10)/55"
        ),
    ],
)
def test_trust_score_table(given: dict[SignalKey, SignalStatus], expected: int) -> None:
    assert trust_score(given) == expected


def test_all_not_applicable_scores_zero() -> None:
    assert trust_score(dict.fromkeys(SignalKey, N)) == 0


def test_a_not_applicable_signal_leaves_both_sums() -> None:
    assert trust_score(statuses(challenge=N, claim=F)) == 73  # 5500 / 75


@pytest.mark.parametrize(
    ("score", "rules", "given", "expected"),
    [
        (100, set(), statuses(), VerdictLabel.trusted),
        (TRUSTED_MIN_SCORE, set(), statuses(), VerdictLabel.trusted),
        (TRUSTED_MIN_SCORE - 1, set(), statuses(), VerdictLabel.need_more_evidence),
        (NEED_MORE_EVIDENCE_MIN_SCORE, set(), statuses(), VerdictLabel.need_more_evidence),
        (NEED_MORE_EVIDENCE_MIN_SCORE - 1, set(), statuses(), VerdictLabel.suspected_fake),
        (0, set(), statuses(), VerdictLabel.suspected_fake),
        (95, set(), statuses(same=F), VerdictLabel.need_more_evidence),
        (95, set(), statuses(reference=F), VerdictLabel.need_more_evidence),
        (95, set(), statuses(reference=U, damage=N), VerdictLabel.trusted),
        (100, {HardRuleCode.challenge_failed}, statuses(), VerdictLabel.need_more_evidence),
        (100, {HardRuleCode.screen_detected}, statuses(), VerdictLabel.need_more_evidence),
        (100, {HardRuleCode.virtual_camera}, statuses(), VerdictLabel.suspected_fake),
        (60, {HardRuleCode.challenge_failed}, statuses(), VerdictLabel.need_more_evidence),
        (30, {HardRuleCode.challenge_failed}, statuses(), VerdictLabel.suspected_fake),
        (30, {HardRuleCode.screen_detected}, statuses(), VerdictLabel.suspected_fake),
    ],
)
def test_label_thresholds(
    score: int, rules: set[HardRuleCode], given: dict[SignalKey, SignalStatus], expected: VerdictLabel
) -> None:
    assert decide_label(score, given, frozenset(rules)) == expected


@pytest.mark.parametrize(
    ("score", "given", "expected"),
    [
        (91, statuses(damage=N, reference=P), VerdictLabel.trusted),
        (91, statuses(damage=N, reference=U), VerdictLabel.need_more_evidence),
        (91, statuses(damage=N, reference=F), VerdictLabel.need_more_evidence),
        (30, statuses(damage=N, reference=U), VerdictLabel.suspected_fake),
    ],
)
def test_group_b_is_trusted_only_when_reference_match_passes(
    score: int, given: dict[SignalKey, SignalStatus], expected: VerdictLabel
) -> None:
    assert decide_label(score, given, frozenset(), wrong_item=True) == expected


def test_group_a_is_not_held_back_by_an_unclear_reference_match() -> None:
    assert decide_label(91, statuses(reference=U), frozenset()) == VerdictLabel.trusted


def test_thai_case_clear_glass_with_a_chipped_claim_is_never_trusted() -> None:
    """Prod 03/12: intact glass, claim "chipped rim", four signals pass, claim_match and damage unclear: was trusted 83."""
    given = statuses(damage=U, claim=U)
    score = trust_score(given)
    assert score == 83
    assert score >= TRUSTED_MIN_SCORE
    label = decide_label(score, given, frozenset())
    assert label == VerdictLabel.need_more_evidence
    assert suggested_action(label) == SuggestedAction.request_more_evidence


def test_an_unclear_claim_match_alone_is_not_trusted_either() -> None:
    given = statuses(claim=U)
    score = trust_score(given)
    assert score == 90
    assert decide_label(score, given, frozenset()) == VerdictLabel.need_more_evidence
    assert decide_label(score, given, frozenset(), wrong_item=True) == VerdictLabel.need_more_evidence


@pytest.mark.parametrize("wrong_item", [False, True], ids=["group-a", "group-b"])
def test_f11_a_failed_claim_match_in_the_first_round_asks_for_more_evidence(wrong_item: bool) -> None:
    """Thai on prod: a faint dent near the bottom, every beat passed, claim_match fail. The buyer must get the extra beat."""
    given = statuses(damage=N if wrong_item else P, claim=F)
    score = trust_score(given)
    assert score >= NEED_MORE_EVIDENCE_MIN_SCORE
    label = decide_label(score, given, frozenset(), wrong_item=wrong_item)
    assert label == VerdictLabel.need_more_evidence
    assert suggested_action(label) == SuggestedAction.request_more_evidence
    assert trust_score(given) == score


@pytest.mark.parametrize("wrong_item", [False, True], ids=["group-a", "group-b"])
def test_f11_a_failed_claim_match_after_the_extra_beat_is_suspected_fake(wrong_item: bool) -> None:
    given = statuses(damage=N if wrong_item else P, claim=F)
    score = trust_score(given)
    label = decide_label(score, given, frozenset(), wrong_item=wrong_item, after_extra=True)
    assert label == VerdictLabel.suspected_fake
    assert suggested_action(label) == SuggestedAction.human_review


def test_f11_without_the_extra_beat_a_failed_claim_match_is_never_suspected_fake() -> None:
    """The extra beat off or expired: there is no re-assessment, so the first-round label stays."""
    for score in range(NEED_MORE_EVIDENCE_MIN_SCORE, 101):
        for rules in (
            frozenset(),
            frozenset({HardRuleCode.challenge_failed}),
            frozenset({HardRuleCode.screen_detected}),
        ):
            assert decide_label(score, statuses(claim=F), rules) == VerdictLabel.need_more_evidence


@pytest.mark.parametrize("after_extra", [False, True], ids=["first-round", "after-extra"])
def test_f11_challenge_failed_keeps_a_failed_claim_match_at_need_more_evidence(after_extra: bool) -> None:
    given = statuses(claim=F, challenge=F)
    rules = frozenset({HardRuleCode.challenge_failed})
    score = trust_score(given)
    assert score >= NEED_MORE_EVIDENCE_MIN_SCORE
    assert decide_label(score, given, rules, after_extra=after_extra) == VerdictLabel.need_more_evidence


def test_f11_after_the_extra_beat_other_failures_and_unclear_claims_are_unchanged() -> None:
    assert decide_label(85, statuses(same=F), frozenset(), after_extra=True) == VerdictLabel.need_more_evidence
    assert decide_label(90, statuses(claim=U), frozenset(), after_extra=True) == VerdictLabel.need_more_evidence
    assert decide_label(100, statuses(), frozenset(), after_extra=True) == VerdictLabel.trusted


@pytest.mark.parametrize("wrong_item", [False, True], ids=["group-a", "group-b"])
def test_every_signal_passing_including_claim_match_is_still_trusted(wrong_item: bool) -> None:
    given = statuses(damage=N if wrong_item else P)
    assert decide_label(trust_score(given), given, frozenset(), wrong_item=wrong_item) == VerdictLabel.trusted


def test_a_failed_claim_match_keeps_the_rules_that_come_before_it() -> None:
    given = statuses(claim=F)
    for after_extra in (False, True):
        assert decide_label(90, given, frozenset({HardRuleCode.virtual_camera}), after_extra=after_extra) == (
            VerdictLabel.suspected_fake
        )
        assert decide_label(90, given, frozenset(), has_frames=False, after_extra=after_extra) == (
            VerdictLabel.need_more_evidence
        )
        # Below 45 it is suspected_fake in either round.
        assert decide_label(44, given, frozenset(), after_extra=after_extra) == VerdictLabel.suspected_fake


def test_a_failed_signal_other_than_claim_match_still_gives_need_more_evidence() -> None:
    assert decide_label(85, statuses(same=F), frozenset()) == VerdictLabel.need_more_evidence
    assert decide_label(85, statuses(damage=F), frozenset()) == VerdictLabel.need_more_evidence


def test_the_claim_rules_do_not_apply_to_an_item_outside_groups_a_and_b() -> None:
    assert decide_label(90, statuses(claim=U), frozenset(), claim_must_pass=False) == VerdictLabel.trusted
    assert decide_label(80, statuses(claim=F), frozenset(), claim_must_pass=False) == VerdictLabel.need_more_evidence


def test_no_captured_frame_caps_the_label_at_need_more_evidence_except_for_a_virtual_camera() -> None:
    low = statuses(F, U, U, U, U, P)
    assert decide_label(10, low, frozenset({HardRuleCode.challenge_failed}), has_frames=False) == (
        VerdictLabel.need_more_evidence
    )
    assert decide_label(10, low, frozenset({HardRuleCode.virtual_camera}), has_frames=False) == (
        VerdictLabel.suspected_fake
    )
    assert decide_label(10, low, frozenset({HardRuleCode.challenge_failed})) == VerdictLabel.suspected_fake


def test_suggested_action_follows_the_label() -> None:
    assert suggested_action(VerdictLabel.trusted) == SuggestedAction.refund
    assert suggested_action(VerdictLabel.need_more_evidence) == SuggestedAction.request_more_evidence
    assert suggested_action(VerdictLabel.suspected_fake) == SuggestedAction.human_review


def test_a_failed_challenge_or_virtual_camera_is_never_trusted_for_any_input() -> None:
    """Every status of the six signals, every set of hard rules, every score: the two hard rules never give trusted."""
    all_statuses = (P, F, U, N)
    codes = list(HardRuleCode)
    rule_sets = [
        frozenset(c for c, keep in zip(codes, mask, strict=True) if keep)
        for mask in itertools.product((False, True), repeat=len(codes))
    ]
    checked = 0
    for combo in itertools.product(all_statuses, repeat=6):
        given = dict(zip(SignalKey, combo, strict=True))
        score = trust_score(given)
        assert 0 <= score <= 100
        for rules in rule_sets:
            label = decide_label(score, given, rules)
            if rules & {HardRuleCode.challenge_failed, HardRuleCode.virtual_camera}:
                assert label != VerdictLabel.trusted
            if label == VerdictLabel.trusted:
                assert score >= TRUSTED_MIN_SCORE
                assert F not in given.values()
                assert not rules
            checked += 1
    assert checked == 4**6 * 2 ** len(codes)


def test_group_b_reference_match_is_worth_more_when_the_item_differs() -> None:
    """The reading of reference_match is inverted for group (b) by the signal mapping; the score only sees statuses."""
    assert trust_score(statuses(damage=N, reference=P)) > trust_score(statuses(damage=N, reference=F))


def test_weights_and_thresholds_are_written_in_the_contract_document() -> None:
    document = (CONTRACT_DOC).read_text(encoding="utf-8")
    assert SCORING_VERSION in document
    for key, weight in WEIGHTS_PCT.items():
        assert any(key.value in line and f"{weight}" in line for line in document.splitlines()), key
    assert str(TRUSTED_MIN_SCORE) in document
    assert str(NEED_MORE_EVIDENCE_MIN_SCORE) in document


def test_the_bundle_schema_still_has_the_two_ajv_rules() -> None:
    """The verdicts below are checked against these defs; fail loudly if the contract renames them."""
    assert {"verdict_signals_rule", "verdict_hard_rules_rule"} <= set(BUNDLE["$defs"])
    assert VERDICT_VALIDATOR.is_valid(json.loads((CONTRACT_EXAMPLE).read_text(encoding="utf-8")))


CONTRACT_DOC = Path(__file__).resolve().parents[4] / "docs" / "contracts" / "ai.md"
CONTRACT_EXAMPLE = Path(__file__).resolve().parents[4] / "contracts" / "examples" / "valid" / "verdict.trusted.json"


@pytest.mark.parametrize("wrong_item", [False, True], ids=["group-a", "group-b"])
@pytest.mark.parametrize("after_extra", [False, True], ids=["first-round", "after-extra"])
def test_f12_a_screen_seen_by_both_checks_is_suspected_fake(wrong_item: bool, after_extra: bool) -> None:
    """Prod 03/12: an AI image of a broken glass shot off a laptop screen. screen_detected and capture_integrity fail."""
    given = statuses(damage=N if wrong_item else P, integrity=F)
    score = trust_score(given)
    assert score >= NEED_MORE_EVIDENCE_MIN_SCORE
    rules = frozenset({HardRuleCode.screen_detected})
    label = decide_label(score, given, rules, wrong_item=wrong_item, after_extra=after_extra)
    assert label == VerdictLabel.suspected_fake
    assert suggested_action(label) == SuggestedAction.human_review


def test_f12_a_screen_alone_is_still_need_more_evidence() -> None:
    """A TV or a screen behind the object: only the beat check saw it."""
    for integrity in (P, U, N):
        given = statuses(integrity=integrity)
        label = decide_label(trust_score(given), given, frozenset({HardRuleCode.screen_detected}))
        assert label == VerdictLabel.need_more_evidence


def test_f12_a_failed_capture_integrity_alone_is_still_need_more_evidence() -> None:
    given = statuses(integrity=F)
    assert decide_label(trust_score(given), given, frozenset()) == VerdictLabel.need_more_evidence


def test_f12_the_screen_rule_comes_after_the_no_frames_rule() -> None:
    given = statuses(integrity=F)
    label = decide_label(100, given, frozenset({HardRuleCode.screen_detected}), has_frames=False)
    assert label == VerdictLabel.need_more_evidence
