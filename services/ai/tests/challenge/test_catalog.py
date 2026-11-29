"""catalog.json and its checks (docs/contracts/ai.md section 4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.challenge.catalog import (
    CATALOG_PATH,
    SIZE_LABEL_TEMPLATE_ID,
    catalog_problems,
    closeup_template,
    default_template,
    load_catalog,
)
from app.challenge.errors import CatalogError
from app.schemas.generated import BeatCatalog, BeatRole, WrongItemKind
from tests.challenge.helpers import contract_errors


def raw_catalog() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return data


def problems_of(data: dict[str, Any]) -> list[str]:
    return catalog_problems(BeatCatalog.model_validate(data))


def template(data: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(t for t in data["templates"] if t["id"] == name)
    return found


def test_catalog_file_is_valid_for_the_contract_and_the_loader() -> None:
    assert contract_errors("beat_catalog", raw_catalog()) == []
    catalog = load_catalog()
    assert 3 <= len(catalog.templates) <= 10
    assert len({t.id for t in catalog.templates}) == len(catalog.templates)
    assert catalog_problems(catalog) == []


def test_each_role_has_exactly_one_default_and_the_size_label_exists() -> None:
    catalog = load_catalog()
    for role in (BeatRole.overview, BeatRole.closeup, BeatRole.rotate):  # extra is P1, no template yet
        defaults = [t for t in catalog.templates if t.role is role and t.wrong_item_kind is None]
        assert len(defaults) == 1
    assert default_template(catalog, BeatRole.overview).id == "overview_fingers"
    assert default_template(catalog, BeatRole.closeup).id == "closeup_point"
    assert default_template(catalog, BeatRole.rotate).id == "rotate_view"
    size = next(t for t in catalog.templates if t.id == SIZE_LABEL_TEMPLATE_ID)
    assert size.role is BeatRole.closeup
    assert size.wrong_item_kind is WrongItemKind.size


def test_every_measured_accuracy_is_still_unknown() -> None:
    assert all(t.measured_accuracy_pct is None for t in load_catalog().templates)


def test_closeup_template_follows_the_wrong_item_kind() -> None:
    catalog = load_catalog()
    assert closeup_template(catalog, WrongItemKind.size).id == SIZE_LABEL_TEMPLATE_ID
    assert closeup_template(catalog, WrongItemKind.color).id == "closeup_point"
    assert closeup_template(catalog, WrongItemKind.model).id == "closeup_point"
    assert closeup_template(catalog, None).id == "closeup_point"


def test_instructions_use_only_the_documented_placeholders() -> None:
    catalog = load_catalog()
    overview = default_template(catalog, BeatRole.overview).instruction_vi
    assert "{product_names}" in overview
    assert "{code}" in catalog.code_instruction_vi
    for t in catalog.templates:
        if t.role is not BeatRole.overview:
            assert "{product_name}" in t.instruction_vi


def test_more_than_ten_templates_is_refused() -> None:
    data = raw_catalog()
    base = template(data, "closeup_point")
    data["templates"] += [
        {**base, "id": f"extra_{n}", "wrong_item_kind": "color" if n == 0 else None} for n in range(7)
    ]
    with pytest.raises(ValidationError):  # the schema model refuses it before our own check
        problems_of(data)


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (lambda d: d["templates"].append({**template(d, "closeup_point")}), "duplicate template id"),
        (lambda d: d["templates"].remove(template(d, "rotate_view")), "role rotate needs exactly one default"),
        (
            lambda d: d["templates"].append({**template(d, "rotate_view"), "id": "rotate_two"}),
            "role rotate needs exactly one default",
        ),
        (lambda d: d["templates"].remove(template(d, "size_label")), "no 'size_label' template"),
        (
            lambda d: template(d, "size_label").update(wrong_item_kind="color"),
            "must be a closeup with wrong_item_kind size",
        ),
        (
            lambda d: template(d, "rotate_view").update(wrong_item_kind="size"),
            "its role is rotate, not closeup",
        ),
        (lambda d: template(d, "closeup_point").update(random_params=[]), "has no random param"),
        (
            lambda d: template(d, "closeup_point").update(
                instruction_vi="Chỉ vào {damage_location_vi} của {product_name}."
            ),
            "is not shown in the instruction",
        ),
        (
            lambda d: template(d, "closeup_point").update(
                instruction_vi="Chỉ vào {damage_location_vi} của {product_name} từ {point_from_vi} {rotate_vi}."
            ),
            "random_params has no 'rotate'",
        ),
        (
            lambda d: template(d, "closeup_point").update(
                instruction_vi="Chỉ vào {damage_location_vi} của {product_names} từ {point_from_vi}."
            ),
            "not allowed for role closeup",
        ),
        (
            lambda d: template(d, "overview_fingers").update(
                instruction_vi="Giơ {fingers} ngón tay bên {hand_side_vi}, {damage_location_vi}, {product_names}."
            ),
            "not allowed for role overview",
        ),
        (
            lambda d: template(d, "closeup_point").update(instruction_vi="Chỉ vào {unknown} từ {point_from_vi}."),
            "unknown placeholder",
        ),
        (
            lambda d: template(d, "closeup_point").update(
                instruction_vi="Chỉ vào {damage_location_vi} từ {point_from_vi}."
            ),
            "does not name the product",
        ),
        (lambda d: template(d, "closeup_point").update(measured_accuracy_pct=80), "under the 90 needed"),
        (lambda d: d.update(code_instruction_vi="Ghi số vào giấy."), "must contain {code}"),
        (lambda d: d.update(code_instruction_vi="Ghi {code} và {fingers}."), "may only use {code}"),
        (
            lambda d: template(d, "closeup_point").update(
                instruction_vi="{product_name} " + "x" * 220 + " {damage_location_vi} {point_from_vi}"
            ),
            "over the limit of 300",
        ),
    ],
)
def test_catalog_edits_that_break_a_rule_are_found(edit: Any, expected: str) -> None:
    data = raw_catalog()
    edit(data)
    assert any(expected in problem for problem in problems_of(data)), problems_of(data)


def test_overview_with_the_code_suffix_still_fits_in_300_characters() -> None:
    data = raw_catalog()
    data["code_instruction_vi"] = "x" * 40 + " {code}"
    template(data, "overview_fingers")["instruction_vi"] += " " + "y" * 100
    assert [p for p in problems_of(data) if "overview_fingers" in p] == []  # fits without the suffix
    data["code_instruction_vi"] = "x" * 150 + " {code}"
    assert any("over the limit of 300" in p for p in problems_of(data))


def test_load_catalog_reports_a_file_that_cannot_be_used(tmp_path: Path) -> None:
    with pytest.raises(CatalogError, match="cannot read"):
        load_catalog(tmp_path / "missing.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{nope", encoding="utf-8")
    with pytest.raises(CatalogError, match="not valid JSON"):
        load_catalog(broken)
    wrong_shape = tmp_path / "shape.json"
    wrong_shape.write_text('{"catalog_version": "x"}', encoding="utf-8")
    with pytest.raises(CatalogError, match="does not match BeatCatalog"):
        load_catalog(wrong_shape)
    data = raw_catalog()
    data["templates"].remove(template(data, "rotate_view"))
    rule = tmp_path / "rule.json"
    rule.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CatalogError, match="invalid catalog"):
        load_catalog(rule)
