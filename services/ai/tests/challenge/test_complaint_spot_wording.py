"""The pointing beats name the defect and rest the fingertip next to it, without covering it (F6).

"chỉ vào miệng chén" let a buyer point anywhere on the rim, away from the chip. ``damage_location_vi`` now holds the
defect and its place ("vết mẻ ở miệng chén"), so the sentences read it as it is, and the default
``DEFAULT_LOCATION_VI`` ("chỗ bạn khiếu nại") must read well in the same places.
"""

from __future__ import annotations

import pytest

from app.challenge.catalog import load_catalog
from app.challenge.wording import DEFAULT_LOCATION_VI, MAX_INSTRUCTION_CHARS, MAX_LOCATION_CHARS, render_instruction
from app.schemas.generated import BeatParams, BeatTemplate, HandSide, PointDirection, RotateDirection

CATALOG = load_catalog()
PRODUCT = "Chén sứ"
LONG_LOCATION = ("vết mẻ ở miệng chén " * 4)[:MAX_LOCATION_CHARS].rstrip()

PARAMS = BeatParams(fingers=2, hand_side=HandSide.right, point_from=PointDirection.top, rotate=RotateDirection.left)

# template id -> the sentence with "{L}" where the damage location goes (the product is "Chén sứ")
EXPECTED = {
    "closeup_point": "Đưa máy lại gần Chén sứ, đặt đầu ngón trỏ sát cạnh {L} (không che nó), từ mép trên khung hình.",
    "extra_claim_point": "Đưa máy lại gần Chén sứ, đặt đầu ngón trỏ sát cạnh {L} (không che nó), từ mép trên khung hình.",
    "rotate_view": "Nhấc Chén sứ lên và nghiêng sang trái để thấy thân hoặc đáy, vẫn giữ {L} trong khung.",
    "extra_damage_angle": "Nhấc Chén sứ lên và nghiêng sang trái để thấy {L} từ một góc khác, vẫn giữ vật trong khung.",
    "extra_same_object": "Để cả Chén sứ trong khung, thấy rõ {L}, giơ 2 ngón tay bên phải.",
}
# the four values of the card: group (a), group (b), no location (the default), the longest one allowed
LOCATIONS = {
    "a": "vết mẻ ở miệng chén",
    "b": "chỗ sai màu ở thân áo",
    "none": None,
    "long": LONG_LOCATION,
}


def _template(template_id: str) -> BeatTemplate:
    return next(t for t in CATALOG.templates if t.id == template_id)


def _render(template_id: str, location: str | None, product: str = PRODUCT) -> str:
    return render_instruction(_template(template_id), PARAMS, product_names=[product], damage_location_vi=location)


def test_the_catalog_version_is_the_one_of_this_change() -> None:
    assert CATALOG.catalog_version == "catalog-2026-12-03c"


def test_the_long_location_is_as_long_as_the_contract_allows() -> None:
    assert MAX_LOCATION_CHARS - 10 < len(LONG_LOCATION) <= MAX_LOCATION_CHARS


def test_the_templates_that_name_the_damage_location_are_the_ones_checked_here() -> None:
    named = {t.id for t in CATALOG.templates if "{damage_location_vi}" in t.instruction_vi}
    assert named == set(EXPECTED)


@pytest.mark.parametrize("template_id", sorted(EXPECTED))
@pytest.mark.parametrize("kind", sorted(LOCATIONS))
def test_each_template_reads_naturally_with_each_kind_of_location(template_id: str, kind: str) -> None:
    location = LOCATIONS[kind]
    shown = location if location is not None else DEFAULT_LOCATION_VI
    text = _render(template_id, location)
    assert text == EXPECTED[template_id].replace("{L}", shown)
    assert "{" not in text and "}" not in text
    assert len(text) <= MAX_INSTRUCTION_CHARS


@pytest.mark.parametrize("template_id", sorted(EXPECTED))
@pytest.mark.parametrize("kind", sorted(LOCATIONS))
def test_a_sentence_never_says_the_complaint_twice_nor_the_location_of_the_product(template_id: str, kind: str) -> None:
    text = _render(template_id, LOCATIONS[kind])
    assert "chỗ bạn khiếu nại ở" not in text
    assert text.count(DEFAULT_LOCATION_VI) <= 1
    assert f" của {PRODUCT}" not in text


@pytest.mark.parametrize("template_id", sorted(EXPECTED))
def test_a_long_product_name_still_fits_with_the_longest_location(template_id: str) -> None:
    text = _render(template_id, LONG_LOCATION, product="Chén sứ men lam vẽ tay " * 6)
    assert len(text) <= MAX_INSTRUCTION_CHARS
    assert LONG_LOCATION in text


def test_no_template_text_says_the_complaint_before_the_location_or_the_location_of_the_product() -> None:
    for t in CATALOG.templates:
        assert "khiếu nại ở {damage_location_vi}" not in t.instruction_vi, t.id
        assert "{damage_location_vi} của {product_name}" not in t.instruction_vi, t.id


@pytest.mark.parametrize("template_id", ["closeup_point", "extra_claim_point"])
def test_the_pointing_templates_rest_the_fingertip_next_to_the_spot_without_covering_it(template_id: str) -> None:
    template = _template(template_id)
    assert "đặt đầu ngón trỏ sát cạnh {damage_location_vi}" in template.instruction_vi.lower()
    assert "(không che nó)" in template.instruction_vi
    assert "{point_from_vi}" in template.instruction_vi
    assert "chỉ vào" not in template.instruction_vi and "chỉ thẳng" not in template.instruction_vi
    must_see = template.must_see_en
    assert "One index fingertip is right next to the spot the buyer complains about, without covering it" in must_see
    assert "coming from the requested direction" in must_see
    assert "the spot is sharp and fully visible" in must_see


@pytest.mark.parametrize("template_id", ["rotate_view", "extra_damage_angle", "extra_same_object"])
def test_the_other_templates_keep_the_idea_of_the_spot_the_buyer_complains_about(template_id: str) -> None:
    must_see = _template(template_id).must_see_en
    assert "the spot the buyer complains about" in must_see or "damaged spot" in must_see


def test_the_two_pointing_templates_use_the_very_same_sentence() -> None:
    closeup = _template("closeup_point").instruction_vi
    assert closeup == (
        "Đưa máy lại gần {product_name}, đặt đầu ngón trỏ sát cạnh {damage_location_vi} (không che nó), từ {point_from_vi}."
    )
    assert _template("extra_claim_point").instruction_vi == closeup
    assert _template("extra_claim_point").must_see_en.endswith(_template("closeup_point").must_see_en.split(". ", 1)[1])


@pytest.mark.parametrize("template_id", ["closeup_point", "extra_claim_point"])
def test_without_a_location_the_pointing_sentence_says_the_spot_you_complain_about(template_id: str) -> None:
    assert _render(template_id, None) == (
        "Đưa máy lại gần Chén sứ, đặt đầu ngón trỏ sát cạnh chỗ bạn khiếu nại (không che nó), từ mép trên khung hình."
    )
    assert _render(template_id, "   ") == _render(template_id, None)


def test_the_rotate_view_keeps_the_location_in_the_frame() -> None:
    assert _template("rotate_view").instruction_vi == (
        "Nhấc {product_name} lên và nghiêng sang {rotate_vi} để thấy thân hoặc đáy, "
        "vẫn giữ {damage_location_vi} trong khung."
    )
