"""``result_violations``: the contract rules a ``ClassifyResult`` must satisfy that Pydantic cannot state.

``contracts/classification.schema.json`` has ``classification_item_rule`` and ``challenge.schema.json`` has
``challenge_beats_rule``. Both are ``x-validation-only``: only a JSON Schema validator enforces them, so the code
that builds a result has to guarantee them (docs/contracts/ai.md section 8). Two more rules are beyond even the
schema: the rotate beat is last with each overview directly before the closeups of its group, and
``classification.items`` has the ``product_id`` of the input in the same order. On top of those, the result must agree
with itself: no challenge when every item is group (c), a full one otherwise, with a beat count of
ceil(n/4) + n + 1, and a handwritten code exactly where ``code_required`` says.

``classify`` builds results that satisfy all of this by construction; this function is the independent check the
tests and ``scripts/eval_classify.py`` use. It returns the broken rules, one sentence each.
"""

from __future__ import annotations

import math

from app.schemas.generated import BeatRole, Challenge, ClassifyInput, ClassifyResult, ComplaintGroup

TIME_LIMIT_S = 20
MAX_GROUP_SIZE = 4


def result_violations(result: ClassifyResult, input: ClassifyInput) -> list[str]:
    """The rules ``result`` breaks for ``input``; an empty list means it is a valid result."""
    items = result.classification.items
    problems: list[str] = []
    if [item.product_id for item in items] != [item.product_id for item in input.items]:
        problems.append("classification.items do not match the product_id of the input, in order")
    for item in items:
        if item.wrong_item_kind is not None and item.group is not ComplaintGroup.wrong_item:
            problems.append(f"item {item.product_id} has a wrong_item_kind but is not group wrong_item")

    playable = [item.product_id for item in items if item.group is not ComplaintGroup.not_verifiable]
    challenge = result.challenge
    if not playable:
        if challenge is not None:
            problems.append("every item is group not_verifiable, so there must be no challenge")
        return problems
    if challenge is None:
        problems.append("items of group physical_damage or wrong_item need a challenge")
        return problems
    problems.extend(challenge_violations(challenge, playable))
    return problems


def challenge_violations(challenge: Challenge, playable: list[str]) -> list[str]:
    problems: list[str] = []
    beats = challenge.beats
    count = len(playable)
    expected_beats = math.ceil(count / MAX_GROUP_SIZE) + count + 1
    if len(beats) != expected_beats:
        problems.append(f"{count} items need {expected_beats} beats, the challenge has {len(beats)}")
    if [beat.index for beat in beats] != list(range(1, len(beats) + 1)):
        problems.append("beats are not numbered 1..n in order")
    for beat in beats:
        if [variant.attempt for variant in beat.variants] != [1, 2]:
            problems.append(f"the variants of beat {beat.index} are not attempt 1 then attempt 2")
        if beat.time_limit_s != TIME_LIMIT_S:
            problems.append(f"beat {beat.index} has time_limit_s {beat.time_limit_s}, not {TIME_LIMIT_S}")
        if beat.role is not BeatRole.overview and len(beat.product_ids) != 1:
            problems.append(f"beat {beat.index} ({beat.role.value}) must show exactly one item")

    roles = [beat.role for beat in beats]
    if not roles or roles[0] is not BeatRole.overview:
        problems.append("beat 1 must be an overview")
    if roles.count(BeatRole.rotate) != 1 or roles[-1] is not BeatRole.rotate:
        problems.append("there must be exactly one rotate beat, and it must be the last")

    # Each overview shows its group, and the closeups that follow show those items one by one.
    covered: list[str] = []
    position = 0
    while position < len(beats) - 1 and beats[position].role is BeatRole.overview:
        group_ids = list(beats[position].product_ids)
        following = beats[position + 1 : position + 1 + len(group_ids)]
        if [b.role for b in following] != [BeatRole.closeup] * len(group_ids) or [
            b.product_ids[0] for b in following
        ] != group_ids:
            problems.append(f"the overview at beat {beats[position].index} is not followed by one closeup per item")
        covered.extend(group_ids)
        position += 1 + len(group_ids)
    if covered != playable:
        problems.append("the groups of the overview beats do not cover the items to photograph, in order")
    sizes = [len(beat.product_ids) for beat in beats if beat.role is BeatRole.overview]
    if sizes and (max(sizes) > MAX_GROUP_SIZE or max(sizes) - min(sizes) > 1):
        problems.append(f"overview groups {sizes} are not at most 4 items and within 1 of each other")
    rotated = [beat.product_ids for beat in beats if beat.role is BeatRole.rotate]
    if rotated and (len(rotated[0]) != 1 or rotated[0][0] not in playable):
        problems.append("the rotate beat does not show one of the items to photograph")

    first_codes = [variant.params.code for variant in beats[0].variants] if beats else []
    if challenge.code_required and (len(first_codes) != 2 or any(code is None for code in first_codes)):
        problems.append("code_required is true but a variant of beat 1 has no code")
    if not challenge.code_required and any(code is not None for code in first_codes):
        problems.append("a variant carries a code but code_required is false")
    for beat in beats[1:]:
        if any(variant.params.code is not None for variant in beat.variants):
            problems.append(f"beat {beat.index} must not carry a code")
    return problems
