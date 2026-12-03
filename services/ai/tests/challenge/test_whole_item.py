"""A complaint about the whole item (wrong colour, wrong model, no spot) gets a close-up of the item (F10).

There is no spot to point at, so the buyer is asked to put one fingertip next to the item, from an edge of the
frame, and to show its colour or shape. The directions are read against the frame on the screen.
"""

from __future__ import annotations

import random

import pytest

from app.challenge import build_challenge, load_catalog
from app.challenge.builder import ChallengeItem
from app.challenge.catalog import (
    WHOLE_ITEM_COLOR_TEMPLATE_ID,
    WHOLE_ITEM_TEMPLATE_ID,
    closeup_template,
    default_template,
)
from app.challenge.wording import POINT_FROM_VI, render_instruction
from app.schemas.generated import (
    BeatParams,
    BeatRole,
    BeatTemplate,
    ComplaintGroup,
    PointDirection,
    WrongItemKind,
)

CATALOG = load_catalog()
EDGES = {
    PointDirection.top: "mép trên khung hình",
    PointDirection.left: "mép trái khung hình",
    PointDirection.right: "mép phải khung hình",
}


def _template(template_id: str) -> BeatTemplate:
    return next(t for t in CATALOG.templates if t.id == template_id)


def _closeup_of(item: ChallengeItem) -> str:
    challenge = build_challenge([item], order_value_vnd=None, catalog=CATALOG, rng=random.Random(5))
    return next(beat.template_id for beat in challenge.beats if beat.role is BeatRole.closeup)


def _item(group: ComplaintGroup, kind: WrongItemKind | None, location: str | None) -> ChallengeItem:
    return ChallengeItem(
        item_id="i1", item_label="Bút highlight", group=group, wrong_item_kind=kind, damage_location_vi=location
    )


def test_the_catalog_version_is_the_one_of_this_change() -> None:
    assert CATALOG.catalog_version == "catalog-2026-12-03c"


def test_the_directions_are_read_against_the_frame_edges() -> None:
    assert dict(POINT_FROM_VI) == EDGES


def test_every_template_with_point_from_reads_naturally() -> None:
    with_direction = [t for t in CATALOG.templates if "{point_from_vi}" in t.instruction_vi]
    assert {t.id for t in with_direction} >= {
        "closeup_point",
        "size_label",
        "extra_claim_point",
        WHOLE_ITEM_TEMPLATE_ID,
        WHOLE_ITEM_COLOR_TEMPLATE_ID,
    }
    for template in with_direction:
        for direction, edge in EDGES.items():
            text = render_instruction(
                template,
                BeatParams(point_from=direction),
                product_names=["Chén sứ"],
                damage_location_vi="vết mẻ ở miệng chén",
            )
            assert f"từ {edge}" in text, template.id
            assert "phía trên" not in text
            assert "từ bên " not in text


def test_the_colour_sentence_is_the_one_of_the_card() -> None:
    text = render_instruction(
        _template(WHOLE_ITEM_COLOR_TEMPLATE_ID),
        BeatParams(point_from=PointDirection.top),
        product_names=["Bút highlight"],
        damage_location_vi=None,
    )
    assert text == (
        "Đưa máy lại gần Bút highlight, đặt đầu ngón trỏ sát cạnh sản phẩm từ mép trên khung hình, "
        "để thấy rõ màu sản phẩm."
    )


def test_the_other_whole_item_sentence_never_says_colour() -> None:
    text = render_instruction(
        _template(WHOLE_ITEM_TEMPLATE_ID),
        BeatParams(point_from=PointDirection.left),
        product_names=["Bút highlight"],
        damage_location_vi=None,
    )
    assert text == (
        "Đưa máy lại gần Bút highlight, đặt đầu ngón trỏ sát cạnh sản phẩm từ mép trái khung hình, "
        "để thấy rõ cả sản phẩm."
    )
    assert "màu" not in text


@pytest.mark.parametrize("template_id", [WHOLE_ITEM_TEMPLATE_ID, WHOLE_ITEM_COLOR_TEMPLATE_ID])
def test_the_whole_item_templates_do_not_ask_for_a_spot(template_id: str) -> None:
    template = _template(template_id)
    assert template.role is BeatRole.closeup
    assert "{damage_location_vi}" not in template.instruction_vi
    assert template.must_see_en == (
        "Close-up of the whole item, sharp, its color and shape clearly visible. One index fingertip is right "
        "next to the item, coming from the requested edge of the frame."
    )
    assert [key.value for key in template.random_params] == ["point_from"]


def test_closeup_template_chooses_by_kind_and_location() -> None:
    assert closeup_template(CATALOG, WrongItemKind.color).id == WHOLE_ITEM_COLOR_TEMPLATE_ID
    assert closeup_template(CATALOG, WrongItemKind.color, has_location=False).id == WHOLE_ITEM_COLOR_TEMPLATE_ID
    assert closeup_template(CATALOG, WrongItemKind.model).id == WHOLE_ITEM_TEMPLATE_ID
    assert closeup_template(CATALOG, WrongItemKind.size).id == "size_label"
    assert closeup_template(CATALOG, WrongItemKind.size, has_location=False).id == "size_label"
    assert closeup_template(CATALOG, None).id == "closeup_point"
    assert closeup_template(CATALOG, None, has_location=False).id == WHOLE_ITEM_TEMPLATE_ID
    assert default_template(CATALOG, BeatRole.closeup).id == "closeup_point"


@pytest.mark.parametrize(
    ("group", "kind", "location", "expected"),
    [
        (ComplaintGroup.wrong_item, WrongItemKind.color, None, WHOLE_ITEM_COLOR_TEMPLATE_ID),
        (ComplaintGroup.wrong_item, WrongItemKind.color, "thân bút", WHOLE_ITEM_COLOR_TEMPLATE_ID),
        (ComplaintGroup.wrong_item, WrongItemKind.model, None, WHOLE_ITEM_TEMPLATE_ID),
        (ComplaintGroup.wrong_item, WrongItemKind.model, "logo", WHOLE_ITEM_TEMPLATE_ID),
        (ComplaintGroup.wrong_item, WrongItemKind.size, None, "size_label"),
        (ComplaintGroup.physical_damage, None, "vết mẻ ở miệng chén", "closeup_point"),
        (ComplaintGroup.physical_damage, None, None, WHOLE_ITEM_TEMPLATE_ID),
        (ComplaintGroup.physical_damage, None, "   ", WHOLE_ITEM_TEMPLATE_ID),
    ],
)
def test_the_builder_picks_the_closeup_template(
    group: ComplaintGroup, kind: WrongItemKind | None, location: str | None, expected: str
) -> None:
    assert _closeup_of(_item(group, kind, location)) == expected


def test_a_built_colour_closeup_reads_like_the_card_with_an_edge_of_the_frame() -> None:
    challenge = build_challenge(
        [_item(ComplaintGroup.wrong_item, WrongItemKind.color, None)],
        order_value_vnd=None,
        catalog=CATALOG,
        rng=random.Random(3),
    )
    beat = next(b for b in challenge.beats if b.role is BeatRole.closeup)
    for variant in beat.variants:
        assert variant.params.point_from is not None
        edge = EDGES[variant.params.point_from]
        assert variant.instruction_vi == (
            f"Đưa máy lại gần Bút highlight, đặt đầu ngón trỏ sát cạnh sản phẩm từ {edge}, để thấy rõ màu sản phẩm."
        )
