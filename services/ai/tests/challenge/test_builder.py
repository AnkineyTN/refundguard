"""build_challenge: structure, randomness and the handwritten code (docs/contracts/ai.md section 4)."""

from __future__ import annotations

import inspect
import random
import re
from collections import Counter

import pytest

from app.challenge.builder import (
    ChallengeItem,
    beat_count,
    build_challenge,
    default_rng,
    high_value_threshold_vnd,
    split_groups,
)
from app.challenge.catalog import load_catalog
from app.challenge.errors import ChallengeError
from app.classify.rules import challenge_violations
from app.schemas.generated import BeatRole, Challenge, ComplaintGroup, WrongItemKind
from tests.challenge.helpers import make_items, model_errors

CATALOG = load_catalog()


def build(count: int, seed: int = 1, *, order_value: int | None = 350_000, **kwargs: object) -> Challenge:
    items = make_items(count, **kwargs)  # type: ignore[arg-type]
    return build_challenge(items, order_value_vnd=order_value, catalog=CATALOG, rng=random.Random(seed))


@pytest.mark.parametrize(
    ("count", "sizes"), [(1, [1]), (4, [4]), (5, [3, 2]), (8, [4, 4]), (9, [3, 3, 3]), (10, [4, 3, 3])]
)
def test_items_are_split_into_groups_that_differ_by_at_most_one(count: int, sizes: list[int]) -> None:
    items = list(range(count))
    groups = split_groups(items)
    assert [len(group) for group in groups] == sizes
    assert [i for group in groups for i in group] == items


@pytest.mark.parametrize("count", range(1, 11))
def test_number_of_beats_is_ceil_n_over_4_plus_n_plus_1(count: int) -> None:
    challenge = build(count)
    expected = -(-count // 4) + count + 1
    assert beat_count(count) == expected
    assert len(challenge.beats) == expected
    assert [beat.index for beat in challenge.beats] == list(range(1, expected + 1))
    assert expected == {1: 3, 4: 6, 5: 8, 10: 14}.get(count, expected)


@pytest.mark.parametrize("count", range(1, 11))
def test_challenge_is_valid_for_the_contract_and_the_structure_rules(count: int) -> None:
    challenge = build(count)
    assert model_errors("challenge", challenge) == []
    assert challenge_violations(challenge, [item.item_id for item in make_items(count)]) == []


@pytest.mark.parametrize("seed", range(20))
def test_overview_comes_before_its_closeups_and_rotate_is_last(seed: int) -> None:
    challenge = build(10, seed)
    ids = [item.item_id for item in make_items(10)]
    roles = [beat.role for beat in challenge.beats]
    assert roles == [
        BeatRole.overview, *[BeatRole.closeup] * 4,
        BeatRole.overview, *[BeatRole.closeup] * 3,
        BeatRole.overview, *[BeatRole.closeup] * 3,
        BeatRole.rotate,
    ]  # fmt: skip
    overview_ids = [beat.item_ids for beat in challenge.beats if beat.role is BeatRole.overview]
    assert overview_ids == [ids[0:4], ids[4:7], ids[7:10]]
    closeup_ids = [beat.item_ids for beat in challenge.beats if beat.role is BeatRole.closeup]
    assert closeup_ids == [[i] for i in ids]
    assert challenge.beats[-1].item_ids[0] in ids


def test_five_items_are_three_plus_two() -> None:
    challenge = build(5)
    overviews = [len(beat.item_ids) for beat in challenge.beats if beat.role is BeatRole.overview]
    assert overviews == [3, 2]
    assert [beat.role.value for beat in challenge.beats] == [
        "overview", "closeup", "closeup", "closeup", "overview", "closeup", "closeup", "rotate",
    ]  # fmt: skip


def test_every_beat_has_a_20_second_limit_and_two_variants_in_order() -> None:
    for count in (1, 5, 10):
        for seed in range(10):
            for beat in build(count, seed).beats:
                assert beat.time_limit_s == 20
                assert [v.attempt for v in beat.variants] == [1, 2]


def test_the_two_variants_draw_independently_so_they_may_match() -> None:
    # rotate_view has 2 values: if the retake always differed, the first try would reveal the retake.
    rotates = [build(1, seed).beats[-1] for seed in range(400)]
    same = sum(1 for beat in rotates if beat.variants[0].params == beat.variants[1].params)
    assert 0.4 * 400 < same < 0.6 * 400
    for first_value in ("left", "right"):
        seconds = Counter(
            str(beat.variants[1].params.rotate.value)  # type: ignore[union-attr]
            for beat in rotates
            if beat.variants[0].params.rotate.value == first_value  # type: ignore[union-attr]
        )
        assert set(seconds) == {"left", "right"}


def test_the_two_variants_of_a_beat_are_different_texts_or_the_same_draw() -> None:
    for seed in range(30):
        for beat in build(3, seed).beats:
            first, second = beat.variants
            assert (first.instruction_vi == second.instruction_vi) == (first.params == second.params)


def test_only_the_random_params_of_each_template_are_drawn() -> None:
    for beat in build(3).beats:
        params = {k for k, v in beat.variants[0].params.model_dump().items() if v is not None}
        assert (
            params
            == {
                BeatRole.overview: {"fingers", "hand_side"},
                BeatRole.closeup: {"point_from"},
                BeatRole.rotate: {"rotate"},
            }[beat.role]
        )


def test_one_item_has_all_sixty_random_combinations() -> None:
    combinations = set()
    for seed in range(4000):
        challenge = build(1, seed)
        combinations.add(tuple(beat.variants[0].params.model_dump_json() for beat in challenge.beats))
    assert len(combinations) == 60
    assert (
        len({(b.role, b.variants[0].params.model_dump_json()) for seed in range(300) for b in build(1, seed).beats})
        == 10 + 3 + 2
    )


def test_the_rotate_item_is_uniform_over_the_items() -> None:
    draws = 5000
    counts = Counter(build(5, seed).beats[-1].item_ids[0] for seed in range(draws))
    assert set(counts) == {item.item_id for item in make_items(5)}
    for number in counts.values():
        assert 0.85 * draws / 5 < number < 1.15 * draws / 5


def test_the_same_seed_gives_the_same_challenge_and_other_seeds_differ() -> None:
    assert build(5, 7) == build(5, 7)
    assert build(5, 7) != build(5, 8)


def test_the_builder_has_no_access_to_the_complaint() -> None:
    assert not any("complaint" in name for name in inspect.signature(build_challenge).parameters)
    assert not any("complaint" in field for field in ChallengeItem.__dataclass_fields__)


def test_default_generator_is_the_operating_system_one() -> None:
    assert isinstance(default_rng(), random.SystemRandom)
    items = make_items(3)
    assert len(build_challenge(items, order_value_vnd=None, catalog=CATALOG).beats) == 5


def test_closeup_template_follows_the_wrong_item_kind() -> None:
    challenge = build(4, kinds={1: WrongItemKind.size, 2: WrongItemKind.color})
    closeups = [beat.template_id for beat in challenge.beats if beat.role is BeatRole.closeup]
    assert closeups == ["closeup_point", "size_label", "closeup_whole_item_color", "closeup_point"]
    assert [b.template_id for b in challenge.beats if b.role is not BeatRole.closeup] == [
        "overview_fingers",
        "rotate_view",
    ]


# --- handwritten code --------------------------------------------------------------------------------------------


def codes(challenge: Challenge) -> list[list[str | None]]:
    return [[v.params.code for v in beat.variants] for beat in challenge.beats]


@pytest.mark.parametrize("order_value", [1_000_000, 1_000_001, 25_000_000])
def test_a_high_value_order_has_a_code_on_the_first_overview_only(order_value: int) -> None:
    challenge = build(5, order_value=order_value)
    assert challenge.code_required is True
    first, *rest = codes(challenge)
    assert all(code is not None and re.fullmatch(r"[0-9]{3}", code) for code in first)
    assert first[0] != first[1]
    assert all(code is None for beat_codes in rest for code in beat_codes)
    assert challenge.beats[0].role is BeatRole.overview
    for variant in challenge.beats[0].variants:
        assert variant.params.code is not None
        assert variant.params.code in variant.instruction_vi
        assert "tờ giấy" in variant.instruction_vi
    assert model_errors("challenge", challenge) == []


@pytest.mark.parametrize("order_value", [None, 0, 999_999])
def test_a_smaller_order_or_an_unknown_value_has_no_code(order_value: int | None) -> None:
    challenge = build(5, order_value=order_value)
    assert challenge.code_required is False
    assert all(code is None for beat_codes in codes(challenge) for code in beat_codes)
    assert not any("tờ giấy" in v.instruction_vi for beat in challenge.beats for v in beat.variants)


def test_the_threshold_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert high_value_threshold_vnd() == 1_000_000
    monkeypatch.setenv("HIGH_VALUE_ORDER_VND", "500000")
    assert build(2, order_value=500_000).code_required is True
    assert build(2, order_value=499_999).code_required is False
    monkeypatch.setenv("HIGH_VALUE_ORDER_VND", "  ")
    assert high_value_threshold_vnd() == 1_000_000


@pytest.mark.parametrize("bad", ["abc", "1.5", "-3", "1,000"])
def test_a_bad_threshold_is_a_deployment_error(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    monkeypatch.setenv("HIGH_VALUE_ORDER_VND", bad)
    with pytest.raises(ChallengeError, match="HIGH_VALUE_ORDER_VND"):
        build(1)


def test_codes_are_spread_over_all_values() -> None:
    drawn = Counter(code for seed in range(3000) for code in codes(build(1, seed, order_value=2_000_000))[0] if code)
    assert len(drawn) > 900


# --- instruction text --------------------------------------------------------------------------------------------


def test_instructions_name_the_items_and_the_spot() -> None:
    challenge = build(3)
    overview, *closeups, rotate = challenge.beats
    for variant in overview.variants:
        assert "Sản phẩm 0, Sản phẩm 1 và Sản phẩm 2" in variant.instruction_vi
        assert "chỗ hỏng" not in variant.instruction_vi
    for beat, number in zip(closeups, range(3), strict=True):
        for variant in beat.variants:
            assert f"Sản phẩm {number}" in variant.instruction_vi
            assert f"chỗ hỏng {number}" in variant.instruction_vi
    rotated = rotate.item_ids[0]
    number = [item.item_id for item in make_items(3)].index(rotated)
    assert all(f"chỗ hỏng {number}" in v.instruction_vi for v in rotate.variants)
    for beat in challenge.beats:
        for variant in beat.variants:
            assert not re.search(r"[{}]", variant.instruction_vi)


def test_a_missing_location_is_said_in_plain_words() -> None:
    item = ChallengeItem("i1", "Áo thun", ComplaintGroup.physical_damage, None, None)
    challenge = build_challenge([item], order_value_vnd=None, catalog=CATALOG, rng=random.Random(3))
    # no location: the close-up is of the whole item (F10), which does not name a spot at all
    assert challenge.beats[1].template_id == "closeup_whole_item"
    assert all("chỗ bạn khiếu nại" not in v.instruction_vi for v in challenge.beats[1].variants)
    assert all("sát cạnh sản phẩm từ mép " in v.instruction_vi for v in challenge.beats[1].variants)


def test_long_product_names_are_shortened_to_fit_300_characters() -> None:
    items = [
        ChallengeItem(f"i{n + 1}", f"{n}" + "Tên rất dài " * 10, ComplaintGroup.physical_damage, None, "x" * 80)
        for n in range(4)
    ]
    for value in (None, 2_000_000):
        challenge = build_challenge(items, order_value_vnd=value, catalog=CATALOG, rng=random.Random(1))
        assert model_errors("challenge", challenge) == []
        assert all(len(v.instruction_vi) <= 300 for beat in challenge.beats for v in beat.variants)
        assert "…" in challenge.beats[0].variants[0].instruction_vi


def test_a_product_name_that_looks_like_a_placeholder_is_not_expanded() -> None:
    item = ChallengeItem("i1", "Áo {fingers} {code}", ComplaintGroup.physical_damage, None, "cổ {rotate_vi}")
    challenge = build_challenge([item], order_value_vnd=5_000_000, catalog=CATALOG, rng=random.Random(2))
    assert "Áo {fingers} {code}" in challenge.beats[0].variants[0].instruction_vi
    assert "cổ {rotate_vi}" in challenge.beats[1].variants[0].instruction_vi


# --- bad calls ---------------------------------------------------------------------------------------------------


def test_bad_items_are_refused() -> None:
    with pytest.raises(ChallengeError, match="1 to 10"):
        build_challenge([], order_value_vnd=None, catalog=CATALOG)
    with pytest.raises(ChallengeError, match="1 to 10"):
        build_challenge(make_items(11), order_value_vnd=None, catalog=CATALOG)
    with pytest.raises(ChallengeError, match="twice"):
        build_challenge([*make_items(2), make_items(1)[0]], order_value_vnd=None, catalog=CATALOG)
    with pytest.raises(ChallengeError, match="not_verifiable"):
        item = ChallengeItem("i1", "x", ComplaintGroup.not_verifiable, None, None)
        build_challenge([item], order_value_vnd=None, catalog=CATALOG)
    with pytest.raises(ChallengeError, match="80"):
        item = ChallengeItem("i1", "x", ComplaintGroup.physical_damage, None, "y" * 81)
        build_challenge([item], order_value_vnd=None, catalog=CATALOG)


def test_the_overview_reads_right_for_one_item_and_for_three() -> None:
    one = build(1, 4).beats[0]
    for variant in one.variants:
        assert variant.instruction_vi.startswith("Đặt Sản phẩm 0 trong khung, giơ ")
        assert "cạnh nhau" not in variant.instruction_vi
        assert variant.instruction_vi.endswith(
            f"ngón tay ở bên {'trái' if variant.params.hand_side.value == 'left' else 'phải'}."
        )  # type: ignore[union-attr]
    three = build(3, 4).beats[0]
    for variant in three.variants:
        assert variant.instruction_vi.startswith("Đặt Sản phẩm 0, Sản phẩm 1 và Sản phẩm 2 trong khung, giơ ")
        assert f"giơ {variant.params.fingers} ngón tay ở bên " in variant.instruction_vi


@pytest.mark.parametrize("count", [1, 3])
def test_the_code_sentence_reads_right_for_one_item_and_for_three(count: int) -> None:
    challenge = build(count, 2, order_value=2_000_000)
    for variant in challenge.beats[0].variants:
        assert variant.instruction_vi.endswith(
            f"Viết số {variant.params.code} lên một tờ giấy và đặt tờ giấy trong khung."
        )
        assert "cạnh các sản phẩm" not in variant.instruction_vi


@pytest.mark.parametrize("name", ["", "   ", "\t"])
def test_a_blank_product_name_is_called_this_item(name: str) -> None:
    item = ChallengeItem("i1", name, ComplaintGroup.physical_damage, None, "miệng")
    challenge = build_challenge([item], order_value_vnd=None, catalog=CATALOG, rng=random.Random(3))
    texts = [v.instruction_vi for beat in challenge.beats for v in beat.variants]
    assert any(t.startswith("Đưa máy lại gần sản phẩm này, đặt đầu ngón trỏ") for t in texts)
    assert not any(" ," in t or "gần ," in t or "  " in t for t in texts)
    assert model_errors("challenge", challenge) == []
