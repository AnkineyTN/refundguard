"""build_challenge: the full challenge for 1 to 10 items, with every random part drawn on the server.

The model never decides how many beats there are, how long each lasts, which template a beat uses or which
numbers and directions come up (AGENTS.md rules 2 and 4): this module does, from ``secrets`` unless a test passes a
seeded generator. The function does not receive the complaint text, so the random part cannot depend on it.

Structure (docs/contracts/ai.md section 4), for the n items of groups (a) and (b):

1. split them, in request order, into ceil(n/4) groups whose sizes differ by at most 1 (5 items: 3 + 2);
2. each group has one overview beat, then one closeup beat per item of the group;
3. the last beat is the only rotate beat, for an item picked with ``rng``.

That is ceil(n/4) + n + 1 beats, numbered from 1. Each beat has ``time_limit_s: 20`` and exactly 2 variants, the
first try and the single retake; each variant draws its own parameters, independently, so the two may match.
An order worth at least ``HIGH_VALUE_ORDER_VND`` (default 1,000,000) also needs a handwritten code: ``code_required``
is true and both variants of the first overview beat carry their own 3-digit code and the code instruction.
"""

from __future__ import annotations

import itertools
import math
import os
import re
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from app.challenge.catalog import closeup_template, default_template
from app.challenge.errors import ChallengeError
from app.challenge.wording import MAX_LOCATION_CHARS, MAX_OVERVIEW_ITEMS, render_instruction
from app.schemas.generated import (
    BeatCatalog,
    BeatParamKey,
    BeatParams,
    BeatRole,
    BeatTemplate,
    BeatVariant,
    Challenge,
    ChallengeBeat,
    ComplaintGroup,
    HandSide,
    PointDirection,
    RotateDirection,
    WrongItemKind,
)

if TYPE_CHECKING:
    import random

TIME_LIMIT_S: Final = 20
MAX_ITEMS: Final = 10
HIGH_VALUE_ENV = "HIGH_VALUE_ORDER_VND"
DEFAULT_HIGH_VALUE_ORDER_VND = 1_000_000
CODE_SPACE = 1000
"""Handwritten codes are 3 digits, 000 to 999."""

_WHOLE_NUMBER = re.compile(r"[0-9]+")

_DOMAINS: Mapping[BeatParamKey, tuple[Any, ...]] = {
    BeatParamKey.fingers: (1, 2, 3, 4, 5),
    BeatParamKey.hand_side: tuple(HandSide),
    BeatParamKey.point_from: tuple(PointDirection),
    BeatParamKey.rotate: tuple(RotateDirection),
}
"""Every value each random parameter can take (docs/contracts/ai.md section 4)."""


@dataclass(frozen=True)
class ChallengeItem:
    """One item to photograph: an item of group (a) or (b), as classified."""

    item_id: str
    item_label: str
    group: ComplaintGroup
    wrong_item_kind: WrongItemKind | None
    damage_location_vi: str | None


def beat_count(item_count: int) -> int:
    """ceil(n/4) + n + 1: the number of beats for n items."""
    return math.ceil(item_count / MAX_OVERVIEW_ITEMS) + item_count + 1


def split_groups[T](items: Sequence[T]) -> list[list[T]]:
    """``items`` in order, in ceil(n/4) groups of at most 4 whose sizes differ by at most 1 (5 gives 3 + 2)."""
    groups = math.ceil(len(items) / MAX_OVERVIEW_ITEMS)
    base, extra = divmod(len(items), groups)
    result: list[list[T]] = []
    start = 0
    for number in range(groups):
        size = base + (1 if number < extra else 0)
        result.append(list(items[start : start + size]))
        start += size
    return result


def default_rng() -> random.Random:
    """The generator behind every real challenge: the operating system's, through ``secrets``."""
    return secrets.SystemRandom()


def high_value_threshold_vnd(env: Mapping[str, str] | None = None) -> int:
    """The order value from which a handwritten code is required: ``HIGH_VALUE_ORDER_VND``, default 1,000,000.

    A blank or missing variable gives the default. Anything else that is not a whole number of VND is a
    deployment mistake and raises ``ChallengeError``.
    """
    source = os.environ if env is None else env
    text = (source.get(HIGH_VALUE_ENV) or "").strip()
    if not text:
        return DEFAULT_HIGH_VALUE_ORDER_VND
    if not _WHOLE_NUMBER.fullmatch(text):
        raise ChallengeError(f"{HIGH_VALUE_ENV} must be a whole number of VND, got {text!r}")
    return int(text)


def build_challenge(
    items: Sequence[ChallengeItem],
    *,
    order_value_vnd: int | None,
    catalog: BeatCatalog,
    rng: random.Random | None = None,
) -> Challenge:
    """The challenge for ``items`` (groups (a) and (b), in request order). ``rng`` defaults to ``default_rng()``.

    Raises ``ChallengeError`` for no item, more than 10, a group (c) item, a repeated ``item_id``, an
    over-long damage location or a bad ``HIGH_VALUE_ORDER_VND``.
    """
    _check_items(items)
    generator = rng if rng is not None else default_rng()
    code_required = order_value_vnd is not None and order_value_vnd >= high_value_threshold_vnd()

    plans: list[tuple[BeatTemplate, list[ChallengeItem]]] = []
    for group in split_groups(items):
        plans.append((default_template(catalog, BeatRole.overview), group))
        plans.extend(
            (
                closeup_template(
                    catalog, item.wrong_item_kind, has_location=bool((item.damage_location_vi or "").strip())
                ),
                [item],
            )
            for item in group
        )
    rotated = items[generator.randrange(len(items))]
    plans.append((default_template(catalog, BeatRole.rotate), [rotated]))

    beats: list[ChallengeBeat] = []
    for index, (template, shown) in enumerate(plans, start=1):
        first, second = _draw_pair(template, generator)
        if code_required and index == 1:
            first_code, second_code = _draw_codes(generator)
            first, second = {**first, "code": first_code}, {**second, "code": second_code}
        variants = [
            _variant(attempt, template, drawn, shown, catalog) for attempt, drawn in enumerate((first, second), start=1)
        ]
        beats.append(
            ChallengeBeat(
                index=index,
                role=template.role,
                template_id=template.id,
                item_ids=[item.item_id for item in shown],
                time_limit_s=TIME_LIMIT_S,
                variants=variants,
            )
        )
    return Challenge(
        schema_version="1.0",
        catalog_version=catalog.catalog_version,
        code_required=code_required,
        beats=beats,
    )


def build_beat(
    index: int,
    template: BeatTemplate,
    item: ChallengeItem,
    *,
    catalog: BeatCatalog,
    rng: random.Random | None = None,
) -> ChallengeBeat:
    """One beat of ``template`` for one item, outside a full challenge (the extra beat, ``app.extra``).

    Each of the two variants draws its own parameters, like the beats of ``build_challenge``. ``rng`` defaults to
    ``default_rng()``. Raises ``ChallengeError`` for a group (c) item or an over-long damage location.
    """
    _check_items([item])
    generator = rng if rng is not None else default_rng()
    first, second = _draw_pair(template, generator)
    variants = [
        _variant(attempt, template, drawn, [item], catalog) for attempt, drawn in enumerate((first, second), start=1)
    ]
    return ChallengeBeat(
        index=index,
        role=template.role,
        template_id=template.id,
        item_ids=[item.item_id],
        time_limit_s=TIME_LIMIT_S,
        variants=variants,
    )


def _check_items(items: Sequence[ChallengeItem]) -> None:
    if not 1 <= len(items) <= MAX_ITEMS:
        raise ChallengeError(f"a challenge needs 1 to {MAX_ITEMS} items, got {len(items)}")
    if len({item.item_id for item in items}) != len(items):
        raise ChallengeError("an item_id appears twice in the items of a challenge")
    for item in items:
        if item.group is ComplaintGroup.not_verifiable:
            raise ChallengeError(f"item {item.item_id} is group not_verifiable, which has no beats")
        if item.damage_location_vi is not None and len(item.damage_location_vi.strip()) > MAX_LOCATION_CHARS:
            raise ChallengeError(f"damage_location_vi of {item.item_id} is over {MAX_LOCATION_CHARS} characters")


def _draw_pair(template: BeatTemplate, rng: random.Random) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parameters for the first try and for the retake: each variant draws its own, independently of the other.

    The two may be the same combination. Forcing the retake to differ would let anyone who saw the first try
    rule out one combination of the retake (for ``rotate_view``, which has 2 values, name it outright).
    """
    return _draw_params(template, rng), _draw_params(template, rng)


def _draw_params(template: BeatTemplate, rng: random.Random) -> dict[str, Any]:
    names = [key.value for key in template.random_params]
    combinations = list(itertools.product(*(_DOMAINS[key] for key in template.random_params)))
    return dict(zip(names, rng.choice(combinations), strict=True))


def _draw_codes(rng: random.Random) -> tuple[str, str]:
    """Two different 3-digit codes, the second uniform over the 999 values the first did not take."""
    first = rng.randrange(CODE_SPACE)
    second = rng.randrange(CODE_SPACE - 1)
    if second >= first:
        second += 1
    return f"{first:03d}", f"{second:03d}"


def _variant(
    attempt: int,
    template: BeatTemplate,
    drawn: Mapping[str, Any],
    shown: Sequence[ChallengeItem],
    catalog: BeatCatalog,
) -> BeatVariant:
    params = BeatParams.model_validate(dict(drawn))
    instruction = render_instruction(
        template,
        params,
        product_names=[item.item_label for item in shown],
        damage_location_vi=shown[0].damage_location_vi if template.role is not BeatRole.overview else None,
        code_instruction_vi=catalog.code_instruction_vi,
    )
    return BeatVariant(attempt=attempt, params=params, instruction_vi=instruction)
