"""classify(): one call for every item, validation, challenge and fallback (docs/contracts/ai.md section 3)."""

from __future__ import annotations

import json
import random
from typing import Any

import pytest

from app.challenge.errors import ChallengeError
from app.classify import PROMPT_VERSION, ClassifyModelOutput, classify
from app.llm.errors import LLMBadRequestError, LLMConfigError, LLMError
from app.llm.fake import FakeBadJSON, FakeJSON, FakeRateLimited, FakeRefused, FakeTimeout, FakeUnavailable
from app.schemas.generated import AiErrorCode, BeatRole, ClassificationSource, ComplaintGroup, WrongItemKind
from tests.challenge.helpers import model_errors, ulid
from tests.classify.helpers import (
    answer,
    assert_fallback,
    assert_valid,
    item_answer,
    make_input,
    model_answer,
    runner_for,
    runner_that_raises,
)


def run(count: int, *replies: Any, seed: int = 1, **overrides: Any):  # type: ignore[no-untyped-def]
    input = make_input(count, **overrides)
    runner, client = runner_for(*replies)
    result = classify(input, runner, rng=random.Random(seed))
    return input, result, client


def test_one_call_classifies_every_item_and_builds_the_challenge() -> None:
    per_item = {
        1: {"group": "wrong_item", "wrong_item_kind": "size", "damage_location_vi": "nhãn cỡ"},
        2: {"group": "not_verifiable", "damage_location_vi": None},
        3: {"product_mismatch": True, "product_mismatch_note_vi": "Màn hình nứt không hợp với áo."},
    }
    input, result, client = run(5, answer(5, per_item))
    assert len(client.calls) == 1
    assert client.calls[0].task.value == "classify"
    classification = result.classification
    assert classification.source is ClassificationSource.model
    assert classification.prompt_version == PROMPT_VERSION
    assert [i.group.value for i in classification.items] == [
        "physical_damage", "wrong_item", "not_verifiable", "physical_damage", "physical_damage",
    ]  # fmt: skip
    assert classification.items[1].wrong_item_kind is WrongItemKind.size
    assert classification.items[1].damage_location_vi == "nhãn cỡ"
    assert classification.items[2].damage_location_vi is None
    assert classification.items[3].product_mismatch is True
    assert classification.items[3].product_mismatch_note_vi == "Màn hình nứt không hợp với áo."
    assert [u.ok for u in classification.llm_usage] == [True]
    assert result.challenge is not None
    # 4 items to photograph (the (c) item has no beat): 1 + 4 + 1 beats; the size item uses the label template.
    assert result.challenge.beats[0].role is BeatRole.overview
    assert len(result.challenge.beats) == 6
    shown = [pid for b in result.challenge.beats for pid in b.product_ids]
    assert ulid(2) not in shown
    assert "size_label" in [b.template_id for b in result.challenge.beats]
    assert_valid(result, input)


@pytest.mark.parametrize("count", range(1, 11))
def test_results_for_one_to_ten_items_are_valid(count: int) -> None:
    input, result, _ = run(count, answer(count))
    assert result.classification.source is ClassificationSource.model
    assert result.challenge is not None
    assert len(result.challenge.beats) == -(-count // 4) + count + 1
    assert_valid(result, input)


def test_when_every_item_is_group_c_there_is_no_challenge() -> None:
    per_item = {i: {"group": "not_verifiable", "damage_location_vi": None} for i in range(3)}
    input, result, _ = run(3, answer(3, per_item))
    assert result.challenge is None
    assert result.classification.source is ClassificationSource.model
    assert_valid(result, input)


def test_the_model_cannot_set_template_beats_or_time() -> None:
    schema = json.dumps(ClassifyModelOutput.model_json_schema())
    for word in ("template", "beat", "time_limit", "attempt", "param", "code"):
        assert word not in schema.replace("product_id", "")


def test_free_text_of_the_model_is_cleaned() -> None:
    per_item = {0: {"damage_location_vi": "<b>miệng</b> {code} \"bình\"", "product_mismatch": True,
                    "product_mismatch_note_vi": "<script>x</script> {y}"}}  # fmt: skip
    input, result, _ = run(1, answer(1, per_item))
    item = result.classification.items[0]
    assert item.damage_location_vi is not None
    assert not any(ch in item.damage_location_vi for ch in '<>{}"')
    assert item.product_mismatch_note_vi is not None
    assert not any(ch in item.product_mismatch_note_vi for ch in "<>{}")
    assert_valid(result, input)


def test_mismatch_without_a_usable_note_gets_the_default_note_and_no_flag_means_no_note() -> None:
    per_item = {0: {"product_mismatch": True, "product_mismatch_note_vi": None},
                1: {"product_mismatch": False, "product_mismatch_note_vi": "Ghi chú thừa"}}  # fmt: skip
    input, result, _ = run(2, answer(2, per_item))
    first, second = result.classification.items
    assert first.product_mismatch_note_vi
    assert second.product_mismatch_note_vi is None
    assert_valid(result, input)


# --- handwritten code ----------------------------------------------------------------------------------------------


def test_a_high_value_order_has_the_code_on_the_first_overview_only() -> None:
    input, result, _ = run(5, answer(5), order_value_vnd=1_500_000)
    assert result.challenge is not None
    assert result.challenge.code_required is True
    codes = [[v.params.code for v in b.variants] for b in result.challenge.beats]
    assert all(codes[0]) and not any(c for beat in codes[1:] for c in beat)
    assert_valid(result, input)


@pytest.mark.parametrize("value", [999_999, None])
def test_a_smaller_order_has_no_code(value: int | None) -> None:
    input, result, _ = run(5, answer(5), order_value_vnd=value)
    assert result.challenge is not None
    assert result.challenge.code_required is False
    assert not any(v.params.code for b in result.challenge.beats for v in b.variants)
    assert_valid(result, input)


def test_the_fallback_also_has_the_code_for_a_high_value_order() -> None:
    input, result, _ = run(2, FakeBadJSON(), FakeBadJSON(), order_value_vnd=3_000_000)
    assert result.challenge is not None and result.challenge.code_required is True
    assert_fallback(result, input)


# --- the answer of the model is wrong -----------------------------------------------------------------------------

THREE = 3


def wrong_answers() -> dict[str, dict[str, Any]]:
    ok = model_answer(THREE)["items"]
    return {
        "missing_item": {"items": ok[:2]},
        "missing_first": {"items": ok[1:]},
        "extra_item": {"items": [*ok, item_answer(9)]},
        "extra_copy": {"items": [*ok, ok[0]]},
        "swapped": {"items": [ok[1], ok[0], ok[2]]},
        "reversed": {"items": ok[::-1]},
        "repeated_id": {"items": [ok[0], ok[0], ok[2]]},
        "unknown_id": {"items": [ok[0], item_answer(1, product_id=ulid(77)), ok[2]]},
        "empty": {"items": []},
        "kind_on_group_a": {"items": [item_answer(0, wrong_item_kind="size"), ok[1], ok[2]]},
        "kind_on_group_c": {"items": [ok[0], item_answer(1, group="not_verifiable", wrong_item_kind="color"), ok[2]]},
    }


@pytest.mark.parametrize("name", list(wrong_answers()))
def test_an_answer_that_fails_the_recheck_gives_the_fallback(name: str) -> None:
    input, result, client = run(THREE, FakeJSON(wrong_answers()[name]))
    assert len(client.calls) == 1  # the re-check does not call the model again
    assert_fallback(result, input)
    assert len(result.classification.llm_usage) == 1


def test_the_fallback_makes_every_item_group_a_even_when_the_model_said_c() -> None:
    per_item = {0: {"group": "not_verifiable"}, 1: {"group": "wrong_item", "wrong_item_kind": "model"}}
    input, result, _ = run(3, FakeJSON({"items": model_answer(3, per_item)["items"][:2]}))
    assert_fallback(result, input)


def test_bad_json_twice_gives_the_fallback_with_both_usages() -> None:
    input, result, client = run(2, FakeBadJSON(), FakeBadJSON())
    assert len(client.calls) == 2
    assert_fallback(result, input)
    usages = result.classification.llm_usage
    assert [u.ok for u in usages] == [False, False]
    assert [u.error_code for u in usages] == [AiErrorCode.llm_bad_output] * 2


def test_bad_json_then_a_good_answer_is_accepted_and_keeps_both_usages() -> None:
    input, result, _ = run(2, FakeBadJSON(), answer(2))
    assert result.classification.source is ClassificationSource.model
    assert [u.ok for u in result.classification.llm_usage] == [False, True]
    assert_valid(result, input)


@pytest.mark.parametrize(
    ("replies", "code"),
    [
        ([FakeTimeout()] * 3, AiErrorCode.llm_timeout),
        ([FakeRateLimited()] * 3, AiErrorCode.llm_rate_limited),
        ([FakeUnavailable()] * 3, AiErrorCode.llm_unavailable),
        ([FakeRefused(input_tokens=50, output_tokens=2)], AiErrorCode.llm_refused),
    ],
)
def test_a_model_error_gives_the_fallback_and_keeps_the_usages(replies: list[Any], code: AiErrorCode) -> None:
    input, result, client = run(4, *replies)
    assert_fallback(result, input)
    usages = result.classification.llm_usage
    assert len(usages) == len(client.calls) >= 1
    assert all(not u.ok and u.error_code is code for u in usages)


def test_a_wrong_answer_in_json_form_is_the_same_as_a_bad_one() -> None:
    wrong_shape = [FakeJSON({"items": "nope"}), FakeJSON([1, 2, 3])]
    input, result, _ = run(2, *wrong_shape)
    assert_fallback(result, input)


@pytest.mark.parametrize("error", [LLMBadRequestError("bad"), LLMConfigError("config")])
def test_any_llm_error_gives_the_fallback(error: LLMError) -> None:
    input = make_input(3)
    runner, _ = runner_that_raises(lambda: error)
    result = classify(input, runner, rng=random.Random(1))
    assert_fallback(result, input)


def test_a_bug_that_is_not_an_llm_error_is_not_hidden() -> None:
    runner, _ = runner_that_raises(lambda: ZeroDivisionError("bug"))
    with pytest.raises(ZeroDivisionError):
        classify(make_input(1), runner)


def test_a_bad_threshold_fails_before_the_model_is_paid_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HIGH_VALUE_ORDER_VND", "lots")
    runner, client = runner_for(answer(1))
    with pytest.raises(ChallengeError):
        classify(make_input(1), runner)
    assert client.calls == []


def test_the_default_generator_is_used_when_none_is_given() -> None:
    runner, _ = runner_for(answer(2))
    result = classify(make_input(2), runner)
    assert result.challenge is not None and len(result.challenge.beats) == 4


def test_the_group_of_each_item_is_independent() -> None:
    per_item = {0: {"group": "wrong_item", "wrong_item_kind": None}, 1: {"group": "not_verifiable"}}
    input, result, _ = run(3, answer(3, per_item))
    groups = [i.group for i in result.classification.items]
    assert groups == [ComplaintGroup.wrong_item, ComplaintGroup.not_verifiable, ComplaintGroup.physical_damage]
    assert_valid(result, input)


@pytest.mark.parametrize("count", range(1, 11))
@pytest.mark.parametrize("failure", ["bad_json_twice", "timeout"])
def test_the_fallback_is_valid_for_the_contract_for_one_to_ten_items(count: int, failure: str) -> None:
    replies = [FakeBadJSON(), FakeBadJSON()] if failure == "bad_json_twice" else [FakeTimeout()] * 3
    input, result, client = run(count, *replies, order_value_vnd=2_000_000)
    assert len(client.calls) == len(replies)
    assert_fallback(result, input)  # includes the check against contracts/generated/bundle.schema.json
    assert model_errors("classify_result", result) == []
    assert result.challenge is not None
    assert len(result.challenge.beats) == -(-count // 4) + count + 1
    assert result.challenge.code_required is True
    assert len(result.classification.llm_usage) == len(replies)


def test_a_repeated_product_id_is_refused_before_the_model_is_called() -> None:
    input = make_input(3)
    input.items[2].product_id = input.items[0].product_id
    runner, client = runner_for(answer(3))
    with pytest.raises(ChallengeError, match="twice"):
        classify(input, runner)
    assert client.calls == []
