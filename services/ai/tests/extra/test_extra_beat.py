"""extra_beat(): the weakest signal, the reasons, the template and the random parameters (docs/contracts/ai.md 6a)."""

from __future__ import annotations

import json
import random
from typing import Any

import pytest

from app.challenge import builder, load_catalog
from app.extra import ExtraBeatError, extra_beat, weakest_signal
from app.schemas.generated import (
    BeatRole,
    ComplaintGroup,
    ExtraBeatInput,
    ExtraBeatReason,
    ExtraBeatResult,
    SignalKey,
    WrongItemKind,
)
from tests.extra.helpers import EXAMPLES, assert_valid, make_input

CATALOG = load_catalog()
EXTRA_TEMPLATE_OF = {
    "same_object": "extra_same_object",
    "damage_consistency": "extra_damage_angle",
    "reference_match": "extra_reference_view",
    "claim_match": "extra_claim_point",
}


def run(extra_input: ExtraBeatInput, seed: int = 1) -> ExtraBeatResult:
    result = extra_beat(extra_input, catalog=CATALOG, rng=random.Random(seed))
    assert_valid(result)
    assert result.llm_usage == []
    assert result.item_id == extra_input.item_id
    assert result.catalog_version == CATALOG.catalog_version
    return result


# the five files of the acceptance of A7 ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("statuses", "target"),
    [
        ({"same_object": "fail", "claim_match": "unclear"}, "same_object"),
        ({"damage_consistency": "fail", "reference_match": "unclear"}, "damage_consistency"),
        ({"reference_match": "fail", "capture_integrity": "unclear"}, "reference_match"),
        ({"claim_match": "unclear"}, "claim_match"),
        # a tie in points lost (15 x 2 = 15 x 2): the signal that comes first in the table of six wins
        ({"reference_match": "fail", "same_object": "fail"}, "same_object"),
    ],
    ids=["same_object", "damage_consistency", "reference_match", "claim_match", "tie"],
)
def test_five_need_more_evidence_files_get_a_beat_on_their_weakest_signal(
    statuses: dict[str, str], target: str
) -> None:
    result = run(make_input(statuses))
    assert result.reason is ExtraBeatReason.ok
    assert result.target_signal is SignalKey(target)
    assert result.beat is not None
    assert result.beat.role is BeatRole.extra
    assert result.beat.template_id == EXTRA_TEMPLATE_OF[target]
    assert result.beat.item_ids == ["i1"]
    assert result.beat.time_limit_s == 20
    assert [v.attempt for v in result.beat.variants] == [1, 2]


def test_the_beat_takes_the_index_of_the_input() -> None:
    beat = run(make_input({"claim_match": "fail"}, index=7)).beat
    assert beat is not None
    assert beat.index == 7


# the weakest signal -----------------------------------------------------------------------------------------------


def test_the_weakest_signal_loses_the_most_points() -> None:
    # same_object unclear loses 15, claim_match unclear loses 20
    assert weakest_signal(make_input({"same_object": "unclear", "claim_match": "unclear"}).verdict) is (
        SignalKey.claim_match
    )
    # a failed same_object loses 30, more than an unclear claim_match (20)
    assert weakest_signal(make_input({"same_object": "fail", "claim_match": "unclear"}).verdict) is (
        SignalKey.same_object
    )


def test_a_tie_goes_to_fail_before_unclear() -> None:
    # capture_integrity fail loses 10 x 2 = 20, claim_match unclear loses 20 x 1 = 20
    verdict = make_input({"capture_integrity": "fail", "claim_match": "unclear"}).verdict
    assert weakest_signal(verdict) is SignalKey.capture_integrity


def test_a_tie_between_equal_statuses_goes_to_the_first_signal_of_the_table() -> None:
    verdict = make_input({"damage_consistency": "unclear", "same_object": "unclear"}).verdict
    assert weakest_signal(verdict) is SignalKey.same_object


def test_a_larger_loss_wins_over_a_signal_that_comes_first() -> None:
    # claim_match fail loses 40; challenge_compliance unclear loses 25: no tie
    verdict = make_input({"claim_match": "fail", "challenge_compliance": "unclear"}).verdict
    assert weakest_signal(verdict) is SignalKey.claim_match


def test_an_unclear_signal_that_loses_more_points_beats_a_fail_that_loses_fewer() -> None:
    # challenge_compliance unclear loses 25 x 1; capture_integrity fail loses 10 x 2 = 20
    verdict = make_input({"challenge_compliance": "unclear", "capture_integrity": "fail"}).verdict
    assert weakest_signal(verdict) is SignalKey.challenge_compliance


def test_pass_and_not_applicable_are_not_weak() -> None:
    verdict = make_input({"damage_consistency": "not_applicable", "claim_match": "unclear"}).verdict
    assert weakest_signal(verdict) is SignalKey.claim_match
    assert weakest_signal(make_input({"damage_consistency": "not_applicable"}).verdict) is None


# every reason other than ok ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("label", ["trusted", "suspected_fake"])
def test_a_label_other_than_need_more_evidence_is_not_eligible(label: str) -> None:
    result = run(make_input({"same_object": "fail"}, label=label))
    assert result.reason is ExtraBeatReason.label_not_eligible
    assert result.target_signal is None
    assert result.beat is None


@pytest.mark.parametrize("code", ["challenge_failed", "virtual_camera", "screen_detected", "duplicate_unit"])
def test_any_hard_rule_stops_the_extra_beat(code: str) -> None:
    result = run(make_input({"same_object": "fail"}, hard_rules=[code]))
    assert result.reason is ExtraBeatReason.hard_rule
    assert result.target_signal is None
    assert result.beat is None


def test_the_label_is_checked_before_the_hard_rules() -> None:
    result = run(make_input({"same_object": "fail"}, label="suspected_fake", hard_rules=["virtual_camera"]))
    assert result.reason is ExtraBeatReason.label_not_eligible


def test_the_hard_rules_are_checked_before_the_weak_signals() -> None:
    result = run(make_input(hard_rules=["screen_detected"]))
    assert result.reason is ExtraBeatReason.hard_rule


def test_every_signal_passing_has_no_weak_signal() -> None:
    result = run(make_input())
    assert result.reason is ExtraBeatReason.no_weak_signal
    assert result.target_signal is None
    assert result.beat is None


def test_not_applicable_signals_alone_have_no_weak_signal() -> None:
    result = run(make_input({"same_object": "not_applicable", "damage_consistency": "not_applicable"}))
    assert result.reason is ExtraBeatReason.no_weak_signal


@pytest.mark.parametrize("signal", ["capture_integrity", "challenge_compliance"])
@pytest.mark.parametrize("status", ["fail", "unclear"])
def test_a_signal_without_a_template_gives_no_template_but_names_the_signal(signal: str, status: str) -> None:
    result = run(make_input({signal: status}))
    assert result.reason is ExtraBeatReason.no_template
    assert result.target_signal is SignalKey(signal)
    assert result.beat is None


def test_a_catalog_without_the_extra_template_gives_no_template() -> None:
    catalog = CATALOG.model_copy(update={"templates": [t for t in CATALOG.templates if t.id != "extra_claim_point"]})
    result = extra_beat(make_input({"claim_match": "fail"}), catalog=catalog, rng=random.Random(1))
    assert result.reason is ExtraBeatReason.no_template
    assert result.target_signal is SignalKey.claim_match
    assert_valid(result)


# input errors -----------------------------------------------------------------------------------------------------


def test_a_group_c_item_is_bad_input() -> None:
    extra_input = make_input({"same_object": "fail"}).model_copy(update={"group": ComplaintGroup.not_verifiable})
    with pytest.raises(ExtraBeatError) as raised:
        extra_beat(extra_input, catalog=CATALOG)
    assert raised.value.code.value == "bad_input"


def test_a_verdict_of_another_item_is_bad_input() -> None:
    with pytest.raises(ExtraBeatError):
        extra_beat(make_input({"same_object": "fail"}, item_id="i2"), catalog=CATALOG)


# the template -----------------------------------------------------------------------------------------------------


def test_the_catalog_has_the_four_extra_templates_with_their_signals() -> None:
    extra = {t.id: t for t in CATALOG.templates if t.role is BeatRole.extra}
    assert {i: t.target_signal.value for i, t in extra.items() if t.target_signal} == {
        "extra_same_object": "same_object",
        "extra_damage_angle": "damage_consistency",
        "extra_reference_view": "reference_match",
        "extra_claim_point": "claim_match",
    }
    assert all(t.wrong_item_kind is None and t.measured_accuracy_pct is None for t in extra.values())
    assert len(CATALOG.templates) == 10


def test_a_wrong_item_kind_template_is_chosen_when_the_catalog_has_one() -> None:
    base = next(t for t in CATALOG.templates if t.id == "extra_claim_point")
    colour = base.model_copy(update={"id": "extra_claim_color", "wrong_item_kind": WrongItemKind.color})
    catalog = CATALOG.model_copy(update={"templates": [*CATALOG.templates, colour]})
    extra_input = make_input(
        {"claim_match": "fail"}, group="wrong_item", wrong_item_kind="color", damage_location_vi=None
    )
    result = extra_beat(extra_input, catalog=catalog, rng=random.Random(1))
    assert result.beat is not None
    assert result.beat.template_id == "extra_claim_color"
    other = make_input({"claim_match": "fail"}, group="wrong_item", wrong_item_kind="size", damage_location_vi=None)
    fallback = extra_beat(other, catalog=catalog, rng=random.Random(1))
    assert fallback.beat is not None
    assert fallback.beat.template_id == "extra_claim_point"


@pytest.mark.parametrize("target", sorted(EXTRA_TEMPLATE_OF))
def test_only_the_random_params_of_the_template_are_drawn(target: str) -> None:
    result = run(make_input({target: "fail"}))
    assert result.beat is not None
    template = next(t for t in CATALOG.templates if t.id == result.beat.template_id)
    wanted = {key.value for key in template.random_params}
    for variant in result.beat.variants:
        drawn = {k for k, v in variant.params.model_dump().items() if v is not None}
        assert drawn == wanted


@pytest.mark.parametrize("target", sorted(EXTRA_TEMPLATE_OF))
@pytest.mark.parametrize("group", ["physical_damage", "wrong_item"])
def test_instructions_are_complete_short_and_readable_without_a_damage_location(target: str, group: str) -> None:
    location = "miệng bình" if group == "physical_damage" else None
    kind = "color" if group == "wrong_item" else None
    extra_input = make_input({target: "fail"}, group=group, wrong_item_kind=kind, damage_location_vi=location)
    result = run(extra_input)
    assert result.beat is not None
    for variant in result.beat.variants:
        text = variant.instruction_vi
        assert 0 < len(text) <= 300
        assert "{" not in text and "}" not in text
        assert extra_input.item_label in text
        if location is not None and "{damage_location_vi}" in _template_text(result.beat.template_id):
            assert location in text
        if location is None:
            assert "chỗ bạn khiếu nại" in text or "{damage_location_vi}" not in _template_text(result.beat.template_id)


def _template_text(template_id: str) -> str:
    return next(t.instruction_vi for t in CATALOG.templates if t.id == template_id)


# randomness -------------------------------------------------------------------------------------------------------


class RecordingRandom(random.Random):
    """A generator that counts the draws, to prove the real draw goes through the one from ``secrets``."""

    instances: list[RecordingRandom] = []  # noqa: RUF012  a test double that tracks itself

    def __init__(self) -> None:
        super().__init__(5)
        self.choices = 0
        RecordingRandom.instances.append(self)

    def choice(self, seq: Any) -> Any:
        self.choices += 1
        return super().choice(seq)


def test_the_parameters_come_from_the_secrets_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    RecordingRandom.instances.clear()
    monkeypatch.setattr(builder.secrets, "SystemRandom", RecordingRandom)
    result = extra_beat(make_input({"same_object": "fail"}), catalog=CATALOG)
    assert result.reason is ExtraBeatReason.ok
    assert len(RecordingRandom.instances) == 1
    assert RecordingRandom.instances[0].choices == 2  # one draw per variant, nothing else
    assert_valid(result)


def test_the_default_generator_is_the_system_one() -> None:
    assert isinstance(builder.default_rng(), random.SystemRandom)


def test_each_variant_draws_its_own_parameters() -> None:
    same = different = 0
    for seed in range(200):
        result = run(make_input({"same_object": "fail"}), seed=seed)
        assert result.beat is not None
        first, second = (v.params for v in result.beat.variants)
        if first == second:
            same += 1
        else:
            different += 1
    assert different > 0
    assert same > 0  # independent: the retake is not forced to differ (10 combinations, so ~10% match)


def test_the_same_seed_gives_the_same_beat_and_other_seeds_other_beats() -> None:
    first = run(make_input({"same_object": "fail"}), seed=3)
    again = run(make_input({"same_object": "fail"}), seed=3)
    assert first == again
    seen = {run(make_input({"same_object": "fail"}), seed=s).model_dump_json() for s in range(30)}
    assert len(seen) > 5


def test_the_package_does_not_import_random_at_run_time() -> None:
    from pathlib import Path

    from app.extra import service

    source = Path(service.__file__).read_text(encoding="utf-8")
    runtime_lines = source.split("if TYPE_CHECKING:")[0]
    assert "import random" not in runtime_lines
    assert "randint" not in source and "random." not in source.replace("random.Random", "")


# the documented examples ------------------------------------------------------------------------------------------


def test_the_documented_request_gives_an_ok_result_on_damage_consistency() -> None:
    raw = json.loads((EXAMPLES / "ai_extra_beat_request.docs.json").read_text(encoding="utf-8"))
    result = run(ExtraBeatInput.model_validate(raw["input"]))
    assert result.reason is ExtraBeatReason.ok
    assert result.target_signal is SignalKey.damage_consistency
    assert result.beat is not None
    assert result.beat.template_id == "extra_damage_angle"
    assert result.beat.index == raw["input"]["index"]


@pytest.mark.parametrize("name", ["extra_beat_result.ok", "extra_beat_result.no-template"])
def test_the_documented_results_are_still_valid(name: str) -> None:
    raw = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    assert ExtraBeatResult.model_validate(raw).llm_usage == []
    from tests.challenge.helpers import contract_errors

    assert contract_errors("extra_beat_result", raw) == []
    assert contract_errors("extra_beat_result_rule", raw) == []
