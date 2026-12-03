"""F7: a failed angle beat (role rotate, or an extra beat with the ``rotate`` param) is not a failed challenge.

It lowers ``challenge_compliance`` to ``unclear`` and adds no ``challenge_failed`` hard rule. Any other failed beat
keeps the old rule. Round things (a bowl, a glass, a flask) make the angle change hard to tell apart.
"""

from __future__ import annotations

from typing import Any

from app.assess.integrity import challenge_facts
from app.schemas.generated import HardRuleCode, SignalKey, SignalStatus, VerdictLabel
from tests.assess.helpers import Mutation, beat_of, fail_beat, make_input, observations, run_assess, schema_errors
from tests.assess.test_extra_beat import add_extra_beat

CHALLENGE = SignalKey.challenge_compliance


def _signal(verdict: Any) -> Any:
    return next(s for s in verdict.signals if s.key is CHALLENGE)


def _codes(verdict: Any) -> list[HardRuleCode]:
    return [rule.code for rule in verdict.hard_rules]


def _extra_with_rotate() -> Mutation:
    def mutate(raw: dict[str, Any]) -> None:
        add_extra_beat()(raw)
        for attempt in beat_of(raw, "extra")["attempts"]:
            attempt["params"] = {"rotate": "left"}

    return mutate


def test_facts_split_the_angle_failure_from_the_others() -> None:
    facts = challenge_facts(make_input(fail_beat("rotate")).beats)
    assert facts.angle_failed_beats == [3]
    assert facts.failed_beats == []
    assert not facts.failed
    assert facts.angle_only

    both = challenge_facts(make_input(fail_beat("rotate"), fail_beat("closeup")).beats)
    assert both.angle_failed_beats == [3] and both.failed_beats == [2]
    assert both.failed and not both.angle_only


def test_only_the_rotate_beat_failing_is_unclear_without_the_hard_rule() -> None:
    verdict, _, _ = run_assess(make_input(fail_beat("rotate")), observations())
    assert _codes(verdict) == []
    signal = _signal(verdict)
    assert signal.status is SignalStatus.unclear
    assert signal.explanation_vi == "Nhịp 3 (đổi góc) chưa đạt; với đồ tròn, góc chụp khó phân biệt."
    # the label is no longer forced by a hard rule
    assert verdict.label is VerdictLabel.trusted
    assert verdict.trust_score == 88
    assert schema_errors(verdict) == []


def test_a_rotate_beat_that_runs_out_of_time_twice_is_the_same() -> None:
    verdict, _, _ = run_assess(make_input(fail_beat("rotate", "late")), observations())
    assert _codes(verdict) == []
    assert _signal(verdict).status is SignalStatus.unclear
    assert schema_errors(verdict) == []


def test_rotate_and_a_pointing_beat_failing_together_is_still_a_failed_challenge() -> None:
    verdict, _, _ = run_assess(make_input(fail_beat("rotate"), fail_beat("closeup")), observations())
    assert HardRuleCode.challenge_failed in _codes(verdict)
    signal = _signal(verdict)
    assert signal.status is SignalStatus.fail
    assert "2" in signal.explanation_vi and "3" in signal.explanation_vi
    assert verdict.label is VerdictLabel.need_more_evidence


def test_an_extra_beat_with_the_rotate_param_is_treated_as_an_angle_beat() -> None:
    verdict, _, _ = run_assess(make_input(_extra_with_rotate(), fail_beat("extra")), observations())
    assert _codes(verdict) == []
    signal = _signal(verdict)
    assert signal.status is SignalStatus.unclear
    assert signal.explanation_vi == "Nhịp 4 (đổi góc) chưa đạt; với đồ tròn, góc chụp khó phân biệt."
    assert schema_errors(verdict) == []


def test_two_angle_beats_failing_are_both_named() -> None:
    verdict, _, _ = run_assess(
        make_input(_extra_with_rotate(), fail_beat("extra"), fail_beat("rotate")), observations()
    )
    assert _codes(verdict) == []
    assert _signal(verdict).explanation_vi == "Nhịp 3, 4 (đổi góc) chưa đạt; với đồ tròn, góc chụp khó phân biệt."


def test_an_extra_beat_without_the_rotate_param_still_fails_the_challenge() -> None:
    verdict, _, _ = run_assess(make_input(add_extra_beat(), fail_beat("extra")), observations())
    assert HardRuleCode.challenge_failed in _codes(verdict)
    assert _signal(verdict).status is SignalStatus.fail


def test_an_extra_beat_with_the_rotate_param_failing_next_to_a_closeup_is_a_failed_challenge() -> None:
    verdict, _, _ = run_assess(
        make_input(_extra_with_rotate(), fail_beat("extra"), fail_beat("closeup")), observations()
    )
    assert HardRuleCode.challenge_failed in _codes(verdict)
    assert _signal(verdict).status is SignalStatus.fail


def test_a_passing_challenge_is_unchanged() -> None:
    verdict, _, _ = run_assess(make_input(), observations())
    assert _codes(verdict) == []
    assert _signal(verdict).status is SignalStatus.pass_
    assert _signal(verdict).explanation_vi == "Cả 3 nhịp đều đạt. Nhịp 1, 3 đạt ở lần chụp lại."
    assert verdict.label is VerdictLabel.trusted
    assert verdict.trust_score == 100
