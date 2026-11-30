"""Load and check the catalog of beat templates (``catalog.json``, docs/contracts/ai.md section 4).

Pydantic (``BeatCatalog``) checks the shape. ``validate_catalog`` checks what the schema cannot say, so that a
catalog edit that would break the challenge fails when the file is loaded and not in front of a buyer:

- ids are unique, and there are at most 10 templates;
- each role (overview, closeup, rotate) has exactly one default template (``wrong_item_kind: null``);
- only a closeup template may have a ``wrong_item_kind``, one template per kind, and the size-label template
  (``size_label``, closeup, kind ``size``) exists;
- every template draws at least one random parameter and shows each of them in its instruction;
- instructions only use the placeholders their role allows, and fit in 300 characters in the worst case;
- a template that A1 measured under 90% is not in the catalog.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from app.challenge.errors import CatalogError
from app.challenge.wording import (
    ALL_PLACEHOLDERS,
    CODE_PLACEHOLDER,
    HAND_SIDE_VI,
    MAX_INSTRUCTION_CHARS,
    MAX_LOCATION_CHARS,
    MAX_OVERVIEW_ITEMS,
    MIN_NAME_CHARS,
    PLACEHOLDER_RE,
    PLACEHOLDERS_BY_ROLE,
    POINT_FROM_VI,
    ROTATE_VI,
    append_sentence,
    join_names,
    render_template,
)
from app.schemas.generated import BeatCatalog, BeatParamKey, BeatRole, BeatTemplate, WrongItemKind

CATALOG_PATH = Path(__file__).with_name("catalog.json")

SIZE_LABEL_TEMPLATE_ID = "size_label"
"""The template that photographs the size label; a size complaint (b) uses it (docs/contracts/ai.md section 4)."""

MAX_TEMPLATES = 10
MIN_ACCURACY_PCT = 90
"""A template that A1 measured below this does not belong in the catalog."""

_PARAM_PLACEHOLDER: dict[BeatParamKey, str] = {
    BeatParamKey.fingers: "fingers",
    BeatParamKey.hand_side: "hand_side_vi",
    BeatParamKey.point_from: "point_from_vi",
    BeatParamKey.rotate: "rotate_vi",
}
_PLACEHOLDER_PARAM = {placeholder: key for key, placeholder in _PARAM_PLACEHOLDER.items()}


def load_catalog(path: Path | str | None = None) -> BeatCatalog:
    """Read ``catalog.json`` (or ``path``), check it with Pydantic and with ``validate_catalog``.

    Raises ``CatalogError`` for a file that cannot be read, is not JSON, does not match ``BeatCatalog`` or
    breaks one of the rules above.
    """
    source = Path(path) if path is not None else CATALOG_PATH
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as error:
        raise CatalogError(f"cannot read the catalog {source.name}: {error.strerror or error}") from error
    try:
        data = json.loads(text)
    except ValueError as error:
        raise CatalogError(f"the catalog {source.name} is not valid JSON: {error}") from error
    try:
        catalog = BeatCatalog.model_validate(data)
    except ValidationError as error:
        first = error.errors(include_url=False, include_input=False)[:3]
        detail = "; ".join(f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}" for e in first)
        raise CatalogError(f"the catalog {source.name} does not match BeatCatalog: {detail}") from error
    validate_catalog(catalog)
    return catalog


def validate_catalog(catalog: BeatCatalog) -> None:
    """Raise ``CatalogError`` listing every rule the catalog breaks."""
    problems = catalog_problems(catalog)
    if problems:
        raise CatalogError("invalid catalog: " + "; ".join(problems))


def catalog_problems(catalog: BeatCatalog) -> list[str]:
    """Every rule the catalog breaks, one sentence each; an empty list means the catalog is usable."""
    problems: list[str] = []
    if len(catalog.templates) > MAX_TEMPLATES:
        problems.append(f"the catalog has {len(catalog.templates)} templates, at most {MAX_TEMPLATES} are allowed")
    ids = [template.id for template in catalog.templates]
    problems.extend(f"duplicate template id {name!r}" for name in sorted({i for i in ids if ids.count(i) > 1}))
    for template in catalog.templates:
        problems.extend(_template_problems(template, catalog.code_instruction_vi))
    problems.extend(_role_problems(catalog))
    problems.extend(_code_instruction_problems(catalog.code_instruction_vi))
    return problems


def default_template(catalog: BeatCatalog, role: BeatRole) -> BeatTemplate:
    """The template of ``role`` with ``wrong_item_kind: null``. ``load_catalog`` guarantees there is one."""
    for template in catalog.templates:
        if template.role is role and template.wrong_item_kind is None:
            return template
    raise CatalogError(f"the catalog has no default template for role {role.value}")


def closeup_template(catalog: BeatCatalog, wrong_item_kind: WrongItemKind | None) -> BeatTemplate:
    """The closeup template for an item: the one of its ``wrong_item_kind`` when the catalog has it, else the default."""
    if wrong_item_kind is not None:
        for template in catalog.templates:
            if template.role is BeatRole.closeup and template.wrong_item_kind is wrong_item_kind:
                return template
    return default_template(catalog, BeatRole.closeup)


def _worst_case_values() -> dict[str, str]:
    """The longest text each placeholder can take once names have been shortened, to prove an instruction fits."""
    name = "x" * MIN_NAME_CHARS
    return {
        "fingers": "5",
        "hand_side_vi": max(HAND_SIDE_VI.values(), key=len),
        "point_from_vi": max(POINT_FROM_VI.values(), key=len),
        "rotate_vi": max(ROTATE_VI.values(), key=len),
        "damage_location_vi": "x" * MAX_LOCATION_CHARS,
        "product_name": name,
        "product_names": join_names([name] * MAX_OVERVIEW_ITEMS),
    }


def _template_problems(template: BeatTemplate, code_instruction_vi: str) -> list[str]:
    name = template.id
    problems: list[str] = []
    if template.wrong_item_kind is not None and template.role is not BeatRole.closeup:
        problems.append(f"template {name!r} has a wrong_item_kind but its role is {template.role.value}, not closeup")
    if not template.random_params:
        problems.append(f"template {name!r} has no random param, so its instruction would be the same every time")
    if len(set(template.random_params)) != len(template.random_params):
        problems.append(f"template {name!r} repeats a random param")
    accuracy = template.measured_accuracy_pct
    if accuracy is not None and accuracy < MIN_ACCURACY_PCT:
        problems.append(
            f"template {name!r} has measured_accuracy_pct {accuracy}, "
            f"under the {MIN_ACCURACY_PCT} needed to be in the catalog"
        )

    text = template.instruction_vi
    used = set(PLACEHOLDER_RE.findall(text))
    if "{" in PLACEHOLDER_RE.sub("", text) or "}" in PLACEHOLDER_RE.sub("", text):
        problems.append(f"instruction of {name!r} has a stray brace")
    allowed = PLACEHOLDERS_BY_ROLE[template.role]
    for item in sorted(used - allowed):
        kind = (
            "an unknown placeholder"
            if item not in ALL_PLACEHOLDERS
            else f"a placeholder not allowed for role {template.role.value}:"
        )
        problems.append(f"instruction of {name!r} has {kind} {{{item}}}")
    declared = {_PARAM_PLACEHOLDER[key] for key in template.random_params}
    for item in sorted((used & set(_PLACEHOLDER_PARAM)) - declared):
        problems.append(
            f"instruction of {name!r} uses {{{item}}} but random_params has no {_PLACEHOLDER_PARAM[item].value!r}"
        )
    for key in template.random_params:
        if _PARAM_PLACEHOLDER[key] not in used:
            problems.append(f"random param {key.value!r} is not shown in the instruction of {name!r}")
    names_placeholder = "product_names" if template.role is BeatRole.overview else "product_name"
    if names_placeholder not in used:
        problems.append(f"instruction of {name!r} does not name the product with {{{names_placeholder}}}")

    if used <= allowed and "{" not in PLACEHOLDER_RE.sub("", text):
        rendered = render_template(text, _worst_case_values())
        if template.role is BeatRole.overview and set(PLACEHOLDER_RE.findall(code_instruction_vi)) == {
            CODE_PLACEHOLDER
        }:
            rendered = append_sentence(rendered, render_template(code_instruction_vi, {CODE_PLACEHOLDER: "000"}))
        if len(rendered) > MAX_INSTRUCTION_CHARS:
            problems.append(
                f"instruction of {name!r} can reach {len(rendered)} characters, "
                f"over the limit of {MAX_INSTRUCTION_CHARS}"
            )
    return problems


def _role_problems(catalog: BeatCatalog) -> list[str]:
    problems: list[str] = []
    for role in BeatRole:
        defaults = [t.id for t in catalog.templates if t.role is role and t.wrong_item_kind is None]
        # The extra beat is P1 (docs/contracts/ai.md section 4): the catalog may have no template for it yet.
        allowed = (0, 1) if role is BeatRole.extra else (1,)
        if len(defaults) not in allowed:
            problems.append(
                f"role {role.value} needs exactly one default template (wrong_item_kind null), has {len(defaults)}"
            )
    kinds = [(t.role, t.wrong_item_kind) for t in catalog.templates if t.wrong_item_kind is not None]
    for role, kind in sorted({k for k in kinds if kinds.count(k) > 1}, key=lambda k: (k[0].value, str(k[1]))):
        problems.append(f"more than one {role.value} template for wrong_item_kind {kind.value if kind else None}")
    size = [t for t in catalog.templates if t.id == SIZE_LABEL_TEMPLATE_ID]
    if not size:
        problems.append(f"the catalog has no {SIZE_LABEL_TEMPLATE_ID!r} template")
    elif size[0].role is not BeatRole.closeup or size[0].wrong_item_kind is not WrongItemKind.size:
        problems.append(f"template {SIZE_LABEL_TEMPLATE_ID!r} must be a closeup with wrong_item_kind size")
    return problems


def _code_instruction_problems(text: str) -> list[str]:
    problems: list[str] = []
    names = set(PLACEHOLDER_RE.findall(text))
    leftover = PLACEHOLDER_RE.sub("", text)
    if "{" in leftover or "}" in leftover:
        problems.append("code_instruction_vi has a stray brace")
    if CODE_PLACEHOLDER not in names:
        problems.append("code_instruction_vi must contain {code}")
    problems.extend(
        f"code_instruction_vi may only use {{{CODE_PLACEHOLDER}}}, not {{{other}}}"
        for other in sorted(names - {CODE_PLACEHOLDER})
    )
    return problems
