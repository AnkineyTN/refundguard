"""result_violations and check_model_output catch what Pydantic and the schema cannot."""

from __future__ import annotations

import random
from collections.abc import Callable

import pytest

from app.classify import ClassifyModelOutput, classify, result_violations
from app.classify.checks import check_model_output, clean_location, clean_note
from app.schemas.generated import BeatRole, ClassifyResult, ComplaintGroup, WrongItemKind
from tests.challenge.helpers import contract_errors, load_example
from tests.classify.helpers import answer, make_input, model_answer, runner_for


def good(count: int = 5) -> tuple[ClassifyResult, object]:
    input = make_input(count)
    runner, _ = runner_for(answer(count))
    return classify(input, runner, rng=random.Random(4)), input


def test_a_good_result_has_no_violation() -> None:
    result, input = good()
    assert result_violations(result, input) == []  # type: ignore[arg-type]


def swap_last_two_beats(result: ClassifyResult) -> None:
    assert result.challenge is not None
    beats = result.challenge.beats
    beats[-1], beats[-2] = beats[-2], beats[-1]


def drop_a_beat(result: ClassifyResult) -> None:
    assert result.challenge is not None
    result.challenge.beats.pop(2)


def change_limit(result: ClassifyResult) -> None:
    assert result.challenge is not None
    object.__setattr__(result.challenge.beats[1], "time_limit_s", 30)


def kind_on_group_a(result: ClassifyResult) -> None:
    result.classification.items[0].wrong_item_kind = WrongItemKind.size


def drop_challenge(result: ClassifyResult) -> None:
    object.__setattr__(result, "challenge", None)


def reorder_items(result: ClassifyResult) -> None:
    items = result.classification.items
    items[0], items[1] = items[1], items[0]


def code_without_flag(result: ClassifyResult) -> None:
    assert result.challenge is not None
    result.challenge.beats[1].variants[0].params.code = "123"


def second_rotate(result: ClassifyResult) -> None:
    assert result.challenge is not None
    object.__setattr__(result.challenge.beats[1], "role", BeatRole.rotate)


@pytest.mark.parametrize(
    ("tamper", "expected"),
    [
        (swap_last_two_beats, "rotate"),
        (drop_a_beat, "beats"),
        (change_limit, "time_limit_s"),
        (kind_on_group_a, "wrong_item_kind"),
        (drop_challenge, "need a challenge"),
        (reorder_items, "do not match"),
        (code_without_flag, "must not carry a code"),
        (second_rotate, "rotate"),
    ],
)
def test_a_tampered_result_is_found(tamper: Callable[[ClassifyResult], None], expected: str) -> None:
    result, input = good()
    tamper(result)
    problems = result_violations(result, input)  # type: ignore[arg-type]
    assert any(expected in p for p in problems), problems


def test_all_group_c_with_a_challenge_is_found() -> None:
    result, input = good(2)
    for item in result.classification.items:
        object.__setattr__(item, "group", ComplaintGroup.not_verifiable)
    assert any("no challenge" in p for p in result_violations(result, input))  # type: ignore[arg-type]


def test_contract_examples_pass_the_same_checks() -> None:
    for name in ("five-items", "physical-damage", "not-verifiable"):
        example = load_example("valid", f"classify_result.{name}")
        assert contract_errors("classify_result", example) == []
        result = ClassifyResult.model_validate(example)
        from app.schemas.generated import ClassifyInput

        input = ClassifyInput.model_validate(
            {
                "request_id": "01KB2Y3J6Q8W4N5T7V9XAC0DEF",
                "order_value_vnd": None,
                "items": [
                    {"item_id": item.item_id, "product_name": "x", "item_label": "x", "complaint_text": "hỏng rồi nhé"}
                    for item in result.classification.items
                ],
            }
        )
        assert result_violations(result, input) == []


def test_check_model_output_reasons() -> None:
    input = make_input(3)
    ok = ClassifyModelOutput.model_validate(model_answer(3))
    assert check_model_output(ok, input) is None
    short = ClassifyModelOutput.model_validate({"items": model_answer(3)["items"][:2]})
    assert check_model_output(short, input) == "missing_item"
    long = ClassifyModelOutput.model_validate({"items": [*model_answer(3)["items"], model_answer(1)["items"][0]]})
    assert check_model_output(long, input) == "duplicate_item"
    swapped = ClassifyModelOutput.model_validate({"items": model_answer(3)["items"][::-1]})
    assert check_model_output(swapped, input) == "wrong_order"


def test_clean_location_keeps_plain_words_only() -> None:
    assert clean_location("miệng bình") == "miệng bình"
    assert clean_location("  đường may  vai trái. ") == "đường may vai trái"
    assert clean_location("<b>cổ</b> {x}") == "b cổ b x"
    assert clean_location(None) is None
    assert clean_location("???") is None
    assert clean_location("một hai ba bốn năm sáu bảy tám chín") is None


def test_clean_note_strips_markup_and_limits_the_length() -> None:
    assert clean_note("<i>Không khớp</i>\nsản phẩm") == "i Không khớp /i sản phẩm"
    assert clean_note("x" * 500) == "x" * 160
    assert clean_note("  ") is None and clean_note(None) is None
