"""Code decides the outcome of a beat from the observations (AGENTS.md rule 3; docs/contracts/ai.md section 5).

``decide`` takes the role and parameters of the attempt and what the model saw. The order is:

1. every frame that was sent is ``blurry``, ``dark``, ``too_far`` or ``obstructed``: ``unclear``, with the hint of
   the first frame's problem (nothing the model says about content can be trusted on such frames);
2. ``screen_or_print_visible``: ``fail`` with ``screen_detected``;
3. the checks of the role, in order. A check that is plainly not met is a ``fail`` with its own hint; one the model
   could not observe (``null``) is ``unclear`` with the same hint. A ``fail`` wins over an ``unclear``, and among
   several of one kind the first in order gives the hint.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from app.challenge import EXTRA_SAME_OBJECT_TEMPLATE_ID, SIZE_LABEL_TEMPLATE_ID, WHOLE_ITEM_TEMPLATE_IDS
from app.schemas.generated import (
    BeatCheckInput,
    BeatCheckItem,
    BeatCheckOutcome,
    BeatObservations,
    BeatParamKey,
    BeatRole,
    ComplaintGroup,
    HintCode,
    ImageQuality,
    WrongItemKind,
)

_QUALITY_HINT: dict[ImageQuality, HintCode] = {
    ImageQuality.blurry: HintCode.blurry,
    ImageQuality.dark: HintCode.dark,
    ImageQuality.too_far: HintCode.too_far,
    ImageQuality.obstructed: HintCode.obstructed,
}


@dataclass(frozen=True)
class Decision:
    outcome: BeatCheckOutcome
    hint_code: HintCode | None


PASS = Decision(BeatCheckOutcome.pass_, None)

# A check returns True (met), False (not met) or None (the model could not tell).
Check = Callable[[], bool | None]


def decide(
    beat_input: BeatCheckInput,
    observed: BeatObservations,
    *,
    sent_frames: int,
    random_params: Collection[BeatParamKey] = (),
) -> Decision:
    """The outcome and the hint code for one attempt. ``sent_frames`` is how many frames the model was given.

    ``random_params`` are the parameters of the template of the beat. Only an ``extra`` beat reads them: its checks
    follow the parameters its template draws (``docs/contracts/ai.md`` section 5).
    """
    qualities = observed.frame_quality
    if len(qualities) != sent_frames or not qualities:
        # ``check_beat`` turns a model that skips a frame into an error before it gets here.
        raise ValueError("frame_quality must have one entry per frame sent")
    if all(quality is not ImageQuality.ok for quality in qualities):
        return Decision(BeatCheckOutcome.unclear, _QUALITY_HINT[qualities[0]])
    if observed.screen_or_print_visible:
        return Decision(BeatCheckOutcome.fail, HintCode.screen_detected)

    first_unclear: HintCode | None = None
    for hint, check in _checks(beat_input, observed, frozenset(random_params)):
        result = check()
        if result is False:
            return Decision(BeatCheckOutcome.fail, hint)
        if result is None and first_unclear is None:
            first_unclear = hint
    if first_unclear is not None:
        return Decision(BeatCheckOutcome.unclear, first_unclear)
    return PASS


def best_frame(qualities: Sequence[ImageQuality], frame_indexes: Sequence[int]) -> int | None:
    """The uploaded index (0-2) of the clearest frame sent; on a tie the later frame, the one held the longest.

    ``qualities`` has one entry per frame sent, in the order of ``frame_indexes``.
    """
    if not frame_indexes or len(qualities) != len(frame_indexes):
        return None
    best_position = 0
    for position, quality in enumerate(qualities):
        if (quality is ImageQuality.ok) >= (qualities[best_position] is ImageQuality.ok):
            best_position = position
    return frame_indexes[best_position]


def _checks(
    beat_input: BeatCheckInput, seen: BeatObservations, random_params: frozenset[BeatParamKey]
) -> list[tuple[HintCode, Check]]:
    role = beat_input.role
    params = beat_input.params
    if role is BeatRole.overview:
        checks: list[tuple[HintCode, Check]] = [
            (HintCode.product_not_visible, lambda: seen.product_visible),
            (HintCode.whole_product_not_visible, lambda: seen.whole_product_visible),
            (HintCode.hand_not_visible, lambda: seen.hand_visible),
            (HintCode.finger_count_mismatch, lambda: _equals(seen.finger_count, params.fingers)),
            (HintCode.wrong_hand_side, lambda: _equals(seen.hand_side, params.hand_side)),
        ]
        if params.code is not None:
            wanted = params.code
            checks.append((HintCode.code_unreadable, lambda: _code_readable(seen.code_read)))
            checks.append((HintCode.code_mismatch, lambda: _code_matches(seen.code_read, wanted)))
        return checks
    if role is BeatRole.closeup:
        checks = [
            (HintCode.product_not_visible, lambda: seen.product_visible),
            (HintCode.hand_not_visible, lambda: seen.hand_visible),
            (HintCode.wrong_point_direction, lambda: _equals(seen.pointing_from, params.point_from)),
        ]
        if beat_input.template_id == SIZE_LABEL_TEMPLATE_ID:
            checks.append((HintCode.label_not_visible, lambda: _label_read(seen.label_text)))
        elif beat_input.template_id not in WHOLE_ITEM_TEMPLATE_IDS:
            # A whole-item close-up has no spot: only the finger's direction is asked, not that it points at a place.
            checks.append((HintCode.not_pointing, lambda: seen.points_at_damage))
            checks.append((HintCode.damage_not_visible, lambda: seen.damage_visible))
        checks.append((HintCode.different_object, lambda: _false_only(seen.same_object_as_compare)))
        return checks
    if role is BeatRole.rotate:
        return [
            (HintCode.product_not_visible, lambda: seen.product_visible),
            (HintCode.view_not_changed, lambda: seen.view_changed),
            (HintCode.wrong_rotation, lambda: _equals(seen.rotation, params.rotate)),
            (HintCode.different_object, lambda: _false_only(seen.same_object_as_compare)),
        ]
    if role is BeatRole.extra:
        return _extra_checks(beat_input, seen, random_params)
    raise ValueError(f"no rule for role {role.value}")


def _extra_checks(
    beat_input: BeatCheckInput, seen: BeatObservations, random_params: frozenset[BeatParamKey]
) -> list[tuple[HintCode, Check]]:
    """The checks of an extra beat: the item, then one group of checks per parameter its template draws.

    The same hints as the other roles. The item and the "same object as the closeup" check always apply; a
    spot of damage is only asked for a group (a) item, since a group (b) item has no damage to see. The template
    ``extra_same_object`` also asks for the whole item (and the damage of a group (a) item) in the frame.
    """
    params = beat_input.params
    checks: list[tuple[HintCode, Check]] = [(HintCode.product_not_visible, lambda: seen.product_visible)]
    has_damage_to_see = not all(item.group is ComplaintGroup.wrong_item for item in beat_input.items)
    if beat_input.template_id == EXTRA_SAME_OBJECT_TEMPLATE_ID:
        # This template shows the whole item with its damage in one frame, which is what ties the shot to the closeup.
        checks.append((HintCode.whole_product_not_visible, lambda: seen.whole_product_visible))
        if has_damage_to_see:
            checks.append((HintCode.damage_not_visible, lambda: seen.damage_visible))
    points = BeatParamKey.point_from in random_params
    if random_params & {BeatParamKey.fingers, BeatParamKey.hand_side} or points:
        checks.append((HintCode.hand_not_visible, lambda: seen.hand_visible))
    if BeatParamKey.fingers in random_params:
        checks.append((HintCode.finger_count_mismatch, lambda: _equals(seen.finger_count, params.fingers)))
    if BeatParamKey.hand_side in random_params:
        checks.append((HintCode.wrong_hand_side, lambda: _equals(seen.hand_side, params.hand_side)))
    if points:
        whole_item = _whole_item_complaint(beat_input.items)
        if not whole_item:
            checks.append((HintCode.not_pointing, lambda: seen.points_at_damage))
        checks.append((HintCode.wrong_point_direction, lambda: _equals(seen.pointing_from, params.point_from)))
        if has_damage_to_see and not whole_item:
            checks.append((HintCode.damage_not_visible, lambda: seen.damage_visible))
    if BeatParamKey.rotate in random_params:
        checks.append((HintCode.view_not_changed, lambda: seen.view_changed))
        checks.append((HintCode.wrong_rotation, lambda: _equals(seen.rotation, params.rotate)))
    checks.append((HintCode.different_object, lambda: _false_only(seen.same_object_as_compare)))
    return checks


def _whole_item_complaint(items: Sequence[BeatCheckItem]) -> bool:
    """True when the complaint is about the whole item, so there is no spot to point at or to see.

    Every item of the beat is either a wrong colour or model (group (b)), or has no damage location. This reads
    the data of the beat, like the template of a closeup does, so an ``extra_claim_point`` beat for such an item
    asks for the finger's direction only (F10).
    """
    return bool(items) and all(
        not (item.damage_location_vi or "").strip()
        or (
            item.group is ComplaintGroup.wrong_item
            and item.wrong_item_kind in (WrongItemKind.color, WrongItemKind.model)
        )
        for item in items
    )


def _equals(seen: object | None, wanted: object) -> bool | None:
    """``None`` when nothing was observed, else whether it is the wanted value."""
    if seen is None:
        return None
    return bool(seen == wanted)


def _false_only(value: bool | None) -> bool:
    """A check that only fails on an explicit ``False``; ``None`` (not applicable) does not block."""
    return value is not False


def _digits(text: str | None) -> str:
    return "".join(char for char in text or "" if char.isdigit())


def _code_readable(code_read: str | None) -> bool | None:
    return None if not _digits(code_read) else True


def _code_matches(code_read: str | None, wanted: str) -> bool | None:
    digits = _digits(code_read)
    if not digits:
        return None
    return digits == wanted


def _label_read(label_text: str | None) -> bool | None:
    return None if label_text is None or not label_text.strip() else True
