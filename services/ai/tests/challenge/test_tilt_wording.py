"""The angle beats ask to lift and tilt the item (F4), because a round plain item turned about its vertical axis
looks the same in the next photo and the checker could never see a change."""

from __future__ import annotations

import random
import re

import pytest

from app.challenge.builder import build_challenge
from app.challenge.catalog import load_catalog
from app.schemas.generated import BeatRole
from tests.challenge.helpers import make_items

CATALOG = load_catalog()
ANGLE_TEMPLATES = ["rotate_view", "extra_damage_angle"]


def test_the_catalog_version_is_the_one_of_this_change() -> None:
    assert CATALOG.catalog_version == "catalog-2026-12-03c"


@pytest.mark.parametrize("template_id", ANGLE_TEMPLATES)
def test_the_instruction_keeps_its_placeholders_and_never_asks_to_turn_about_the_vertical_axis(
    template_id: str,
) -> None:
    template = next(t for t in CATALOG.templates if t.id == template_id)
    text = template.instruction_vi
    for placeholder in ("{product_name}", "{rotate_vi}", "{damage_location_vi}"):
        assert placeholder in text
    assert "nghiêng" in text
    assert not re.search(r"\b[Xx]oay\b", text)


def test_the_rotate_view_asks_for_lifting_tilting_and_keeping_the_spot() -> None:
    template = next(t for t in CATALOG.templates if t.id == "rotate_view")
    assert template.instruction_vi.startswith("Nhấc {product_name} lên và nghiêng sang {rotate_vi}")
    assert "thân hoặc đáy" in template.instruction_vi
    assert "{damage_location_vi} trong khung" in template.instruction_vi
    must_see = template.must_see_en
    for idea in ("lifted and tilted", "hand holds it", "same object", "stays in the frame"):
        assert idea in must_see
    assert "turned toward" not in must_see


def test_the_extra_damage_angle_asks_to_tilt_and_show_the_spot_from_another_angle() -> None:
    template = next(t for t in CATALOG.templates if t.id == "extra_damage_angle")
    assert "nghiêng" in template.instruction_vi
    assert "{damage_location_vi} từ một góc khác" in template.instruction_vi
    assert "tilted" in template.must_see_en
    assert "turned toward" not in template.must_see_en
    assert "stays in the frame" in template.must_see_en


def test_the_builder_fills_the_side_and_the_complaint_location_of_the_rotate_beat() -> None:
    challenge = build_challenge(make_items(1), order_value_vnd=None, catalog=CATALOG, rng=random.Random(3))
    beat = next(b for b in challenge.beats if b.role is BeatRole.rotate)
    assert beat.template_id == "rotate_view"
    sides = set()
    for variant in beat.variants:
        side = variant.params.rotate
        assert side is not None
        sides.add(side.value)
        words = {"left": "trái", "right": "phải"}[side.value]
        assert variant.instruction_vi.startswith("Nhấc Sản phẩm 0 lên và nghiêng sang " + words)
        assert "chỗ hỏng 0 trong khung" in variant.instruction_vi
        assert "{" not in variant.instruction_vi
    assert sides == {"left", "right"}
