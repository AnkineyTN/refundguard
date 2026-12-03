"""Score, label and suggested action: pure functions of the signal statuses and the hard rules.

The numbers here are the ones written in ``docs/contracts/ai.md`` section 6 (``scoring-v6``). Change a number
and the version together, and update the document in the same change.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.schemas.generated import HardRuleCode, SignalKey, SignalStatus, SuggestedAction, VerdictLabel

SCORING_VERSION = "scoring-v6"

WEIGHTS_PCT: Mapping[SignalKey, int] = {
    SignalKey.challenge_compliance: 25,
    SignalKey.same_object: 15,
    SignalKey.damage_consistency: 15,
    SignalKey.reference_match: 15,
    SignalKey.claim_match: 20,
    SignalKey.capture_integrity: 10,
}
"""Public weights; the six add up to 100. They are shown in ``Signal.weight_pct`` even for a signal that does not count."""

POINTS_PCT: Mapping[SignalStatus, int] = {
    SignalStatus.pass_: 100,
    SignalStatus.unclear: 50,
    SignalStatus.fail: 0,
}
"""Share of its weight a signal earns. ``not_applicable`` is absent on purpose: it leaves the score entirely."""

TRUSTED_MIN_SCORE = 80
"""``trusted`` needs at least this score, no failed signal and no blocking hard rule."""
NEED_MORE_EVIDENCE_MIN_SCORE = 45
"""Below this score the label is ``suspected_fake``."""

BLOCKS_TRUSTED: frozenset[HardRuleCode] = frozenset(
    {
        HardRuleCode.challenge_failed,
        HardRuleCode.virtual_camera,
        HardRuleCode.screen_detected,
        HardRuleCode.duplicate_unit,
    }
)
FORCES_SUSPECTED: frozenset[HardRuleCode] = frozenset({HardRuleCode.virtual_camera})


def trust_score(statuses: Mapping[SignalKey, SignalStatus]) -> int:
    """0-100: each counted signal earns ``weight x points`` and the total is divided by the counted weight.

    ``not_applicable`` signals are left out of both sums, so the remaining weights are scaled up to 100.
    The result is rounded half up. When no signal counts the score is 0.
    """
    earned = 0
    counted = 0
    for key, status in statuses.items():
        points = POINTS_PCT.get(status)
        if points is None:
            continue
        earned += WEIGHTS_PCT[key] * points
        counted += WEIGHTS_PCT[key]
    if counted == 0:
        return 0
    return (2 * earned + counted) // (2 * counted)


def decide_label(
    score: int,
    statuses: Mapping[SignalKey, SignalStatus],
    hard_rules: frozenset[HardRuleCode],
    *,
    wrong_item: bool = False,
    has_frames: bool = True,
    claim_must_pass: bool = True,
    after_extra: bool = False,
) -> VerdictLabel:
    """Label from the score and the hard rules; the model has no say.

    In order:

    - ``virtual_camera``: ``suspected_fake``, whatever the score.
    - no captured frame at all: at most ``need_more_evidence``. Having no photo is not evidence of a fake.
    - score below 45: ``suspected_fake``.
    - ``claim_match`` is ``fail`` (group (a) or (b)), the item already has its extra beat (``after_extra``) and there
      is no ``challenge_failed``: ``suspected_fake``. The spot of the complaint was seen clearly twice and does not
      show what the buyer says. In the first round the same ``fail`` is only ``need_more_evidence``: a faint dent is
      hard to see and an honest buyer must get the extra beat ``extra_claim_point`` (prod 03/12). Without an extra beat
      (switched off, expired, not offered) there is no re-assessment, so the first-round label stays.
    - ``screen_detected`` and ``capture_integrity`` is ``fail``: ``suspected_fake``. The screen was seen by two
      independent checks (the beat check and the integrity check). Only one of them is the next rule (a TV or a
      screen behind the object must not be reported as a fake). Applies to every group (F12).
    - ``challenge_failed``, ``screen_detected`` or ``duplicate_unit``, or any failed signal (this includes a
      ``claim_match`` ``fail`` that did not reach the rule above), or score below 80: ``need_more_evidence``.
    - group (b) (``wrong_item``) with ``reference_match`` other than ``pass``: at most ``need_more_evidence``.
      The reference photo is the only own evidence for a wrong-item complaint and a color is easily "unclear"
      under bad light, so that is not enough for ``trusted``. The score is not changed by this rule.
    - group (a) or (b) with ``claim_match`` other than ``pass`` (``unclear`` or missing): at most ``need_more_evidence``,
      so that the extra beat ``extra_claim_point`` can be offered. Four passing signals only prove a real object filmed
      live, not the claim (prod 03/12: an intact glass, claim "chipped rim", labelled ``trusted`` with 83).
    - otherwise ``trusted``.

    ``claim_must_pass`` is true for items of group (a) and (b), the only groups ``assess`` runs on. Pass false for any
    other item and the two ``claim_match`` rules do not apply. The score is not changed by these rules.
    """
    if hard_rules & FORCES_SUSPECTED:
        return VerdictLabel.suspected_fake
    if not has_frames:
        return VerdictLabel.need_more_evidence
    if score < NEED_MORE_EVIDENCE_MIN_SCORE:
        return VerdictLabel.suspected_fake
    claim = statuses.get(SignalKey.claim_match)
    if (
        claim_must_pass
        and claim == SignalStatus.fail
        and after_extra
        and HardRuleCode.challenge_failed not in hard_rules
    ):
        return VerdictLabel.suspected_fake
    if (
        HardRuleCode.screen_detected in hard_rules
        and statuses.get(SignalKey.capture_integrity) == SignalStatus.fail
    ):
        return VerdictLabel.suspected_fake
    if hard_rules & BLOCKS_TRUSTED:
        return VerdictLabel.need_more_evidence
    if any(status == SignalStatus.fail for status in statuses.values()):
        return VerdictLabel.need_more_evidence
    if score < TRUSTED_MIN_SCORE:
        return VerdictLabel.need_more_evidence
    if wrong_item and statuses.get(SignalKey.reference_match) != SignalStatus.pass_:
        return VerdictLabel.need_more_evidence
    if claim_must_pass and claim != SignalStatus.pass_:
        return VerdictLabel.need_more_evidence
    return VerdictLabel.trusted


def suggested_action(label: VerdictLabel) -> SuggestedAction:
    if label == VerdictLabel.trusted:
        return SuggestedAction.refund
    if label == VerdictLabel.need_more_evidence:
        return SuggestedAction.request_more_evidence
    return SuggestedAction.human_review
