"""The Vietnamese text of a beat: the words behind each placeholder and the renderer.

``instruction_vi`` of a catalog template uses the placeholders of ``docs/contracts/ai.md`` section 4:
``{fingers}``, ``{hand_side_vi}``, ``{point_from_vi}``, ``{rotate_vi}``, ``{damage_location_vi}``,
``{product_name}`` (closeup and rotate beats) and ``{product_names}`` (overview beats). The suffix
``code_instruction_vi`` has ``{code}``.

Substitution is a single pass over the template: a value that happens to look like a placeholder (a product
name or the damage location comes from other people's words) is data and is never expanded.

Item labels are up to 140 characters and an overview names up to 4 of them, so ``render_instruction`` shortens
the names, longest first, until the sentence fits the 300 characters of ``BeatVariant.instruction_vi``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from app.challenge.errors import ChallengeError
from app.schemas.generated import BeatParams, BeatRole, BeatTemplate, HandSide, PointDirection, RotateDirection

PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
PARAM_PLACEHOLDERS = frozenset({"fingers", "hand_side_vi", "point_from_vi", "rotate_vi"})
PLACEHOLDERS_BY_ROLE: Mapping[BeatRole, frozenset[str]] = {
    BeatRole.overview: PARAM_PLACEHOLDERS | {"product_names"},
    BeatRole.closeup: PARAM_PLACEHOLDERS | {"product_name", "damage_location_vi"},
    BeatRole.rotate: PARAM_PLACEHOLDERS | {"product_name", "damage_location_vi"},
    BeatRole.extra: PARAM_PLACEHOLDERS | {"product_name", "damage_location_vi"},
}
"""The placeholders each role may use. An overview shows several items, so it has no single damage location."""
ALL_PLACEHOLDERS = frozenset().union(*PLACEHOLDERS_BY_ROLE.values())
CODE_PLACEHOLDER = "code"

MAX_LOCATION_CHARS = 80
"""``ClassificationItem.damage_location_vi`` allows at most this many characters."""
MAX_INSTRUCTION_CHARS = 300
"""``BeatVariant.instruction_vi`` allows at most this many characters."""
MAX_NAME_CHARS = 140
"""``ClassifyItemInput.item_label`` allows at most this many characters."""
MIN_NAME_CHARS = 8
"""The shortest a product name is cut to when a sentence is too long."""
MAX_OVERVIEW_ITEMS = 4

DEFAULT_NAME_VI = "sản phẩm này"
"""Said instead of a product name that is empty once its spaces are cut ("this item")."""
DEFAULT_LOCATION_VI = "chỗ bạn khiếu nại"
"""Said instead of the damage location when the classifier found none ("the spot you complained about")."""

HAND_SIDE_VI: Mapping[HandSide, str] = {HandSide.left: "trái", HandSide.right: "phải"}
"""Read after "bên": "giơ 3 ngón tay bên trái"."""
POINT_FROM_VI: Mapping[PointDirection, str] = {
    PointDirection.top: "mép trên khung hình",
    PointDirection.left: "mép trái khung hình",
    PointDirection.right: "mép phải khung hình",
}
"""Read after "từ", against the frame on the screen: "đặt ngón trỏ sát cạnh vết mẻ, từ mép trên khung hình"."""
ROTATE_VI: Mapping[RotateDirection, str] = {RotateDirection.left: "trái", RotateDirection.right: "phải"}
"""Read after "sang": "xoay sang phải"."""

_ELLIPSIS = "…"


def render_template(text: str, values: Mapping[str, str]) -> str:
    """Replace every ``{name}`` of ``text`` by ``values[name]`` in one pass. A name without a value is an error."""

    def substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise ChallengeError(f"no value for the placeholder {{{name}}}")
        return values[name]

    return PLACEHOLDER_RE.sub(substitute, text)


def shorten(text: str, limit: int) -> str:
    """``text`` cut to at most ``limit`` characters, with an ellipsis when something was cut."""
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + _ELLIPSIS


def join_names(names: Sequence[str]) -> str:
    """ "A", "A và B", "A, B và C"."""
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " và " + names[-1]


def param_values(params: BeatParams) -> dict[str, str]:
    """The text for each placeholder that the parameters of one variant can fill."""
    values: dict[str, str] = {}
    if params.fingers is not None:
        values["fingers"] = str(params.fingers)
    if params.hand_side is not None:
        values["hand_side_vi"] = HAND_SIDE_VI[params.hand_side]
    if params.point_from is not None:
        values["point_from_vi"] = POINT_FROM_VI[params.point_from]
    if params.rotate is not None:
        values["rotate_vi"] = ROTATE_VI[params.rotate]
    return values


def render_instruction(
    template: BeatTemplate,
    params: BeatParams,
    *,
    product_names: Sequence[str],
    damage_location_vi: str | None = None,
    code_instruction_vi: str | None = None,
) -> str:
    """The sentence the buyer reads for one variant of a beat.

    ``product_names`` are the items the beat shows (one for a closeup or rotate beat, up to 4 for an overview).
    When ``params`` carries a handwritten ``code``, ``code_instruction_vi`` (the catalog's suffix) is added after
    the sentence. Raises ``ChallengeError`` when no shortening of the names makes the sentence fit.
    """
    if not product_names:
        raise ChallengeError("a beat needs at least one product name")
    if params.code is not None and code_instruction_vi is None:
        raise ChallengeError("the params carry a code but code_instruction_vi was not given")
    location = (damage_location_vi or "").strip() or DEFAULT_LOCATION_VI
    base = param_values(params) | {"damage_location_vi": location}
    suffix = ""
    if params.code is not None and code_instruction_vi is not None:
        suffix = render_template(code_instruction_vi, {CODE_PLACEHOLDER: params.code})

    limit = MAX_NAME_CHARS
    while True:
        names = [shorten(name.strip(), limit) or DEFAULT_NAME_VI for name in product_names]
        values = base | {"product_name": names[0], "product_names": join_names(names)}
        text = render_template(template.instruction_vi, values)
        if suffix:
            text = append_sentence(text, suffix)
        if len(text) <= MAX_INSTRUCTION_CHARS:
            return text
        if limit <= MIN_NAME_CHARS:
            raise ChallengeError(f"the instruction of {template.id!r} is {len(text)} characters, over the limit")
        limit = max(MIN_NAME_CHARS, limit - 8)


def append_sentence(text: str, suffix: str) -> str:
    """``suffix`` after ``text``, with a full stop added to ``text`` first when it has none."""
    text = text.rstrip()
    if not text.endswith((".", "!", "?")):
        text += "."
    return f"{text} {suffix}"
