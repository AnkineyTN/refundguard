"""classify(): turn the items of one request into a ``ClassifyResult`` (docs/contracts/ai.md sections 3 and 4).

One call to the model (``runner.run``, task ``classify``, fast tier) covers every item and returns, for each, the
group, the kind of wrong item, the damage location and the product-mismatch flag. Code then decides everything else:

1. the answer is re-checked (``check_model_output``): the same ``product_id`` in the same order, each once, and a
   ``wrong_item_kind`` only for group (b);
2. the challenge (3 to 15 beats, 20 seconds, templates, random parts, handwritten code for high-value orders) comes
   from ``build_challenge`` and never from the model; it is ``None`` when every item is group (c);
3. a wrong answer, or any ``LLMError`` whatever its code, gives the fallback: ``source: "fallback"``, every item
   group (a) with no location and no mismatch flag. It is never an exception, so a buyer is never blocked by the
   classifier.

``classification.llm_usage`` keeps the usage of every attempt, failed ones included, so that C4 can add up the
cost. A fallback that comes from an error carries the usages of that error (``LLMError.usages``).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.challenge.builder import ChallengeItem, build_challenge, default_rng, high_value_threshold_vnd
from app.challenge.catalog import load_catalog
from app.challenge.errors import ChallengeError
from app.classify.checks import DEFAULT_MISMATCH_NOTE_VI, check_model_output, clean_location, clean_note
from app.classify.model_output import ClassifyItemOutput, ClassifyModelOutput
from app.classify.prompt import PROMPT_VERSION, build_system_prompt, build_user_text
from app.llm.errors import LLMError
from app.llm.runner import LLMRunner
from app.schemas.generated import (
    BeatCatalog,
    Challenge,
    Classification,
    ClassificationItem,
    ClassificationSource,
    ClassifyInput,
    ClassifyResult,
    ComplaintGroup,
    LlmTask,
    LlmUsage,
)

if TYPE_CHECKING:
    import random

logger = logging.getLogger(__name__)


def classify(
    input: ClassifyInput,
    runner: LLMRunner,
    *,
    catalog: BeatCatalog | None = None,
    rng: random.Random | None = None,
) -> ClassifyResult:
    """Classify every item of a request. ``catalog`` defaults to ``catalog.json``; ``rng`` to ``secrets.SystemRandom()``.

    Does not raise for anything the model does. It raises ``ChallengeError`` for a bad ``HIGH_VALUE_ORDER_VND``
    or catalog (a deployment mistake) and for a ``product_id`` that appears twice in the input; both are found
    before the model is called. It lets an exception that is not an
    ``LLMError`` through, because that is a bug and not a bad answer.
    """
    active_catalog = catalog if catalog is not None else load_catalog()
    generator = rng if rng is not None else default_rng()
    high_value_threshold_vnd()  # a bad HIGH_VALUE_ORDER_VND must fail here, before the model is paid for
    if len({item.product_id for item in input.items}) != len(input.items):
        raise ChallengeError("a product_id appears twice in the items of a request")  # also before the model call

    try:
        answer = runner.run(
            task=LlmTask.classify,
            output_model=ClassifyModelOutput,
            system=build_system_prompt(),
            user_text=build_user_text(input),
        )
    except LLMError as error:
        logger.warning("classify_fallback request_id=%s reason=llm_error:%s", input.request_id, error.code.value)
        return _fallback(input, active_catalog, generator, error.usages)

    problem = check_model_output(answer.output, input)
    if problem is not None:
        logger.warning("classify_fallback request_id=%s reason=%s", input.request_id, problem)
        return _fallback(input, active_catalog, generator, answer.usages)
    return _from_model(input, answer.output, answer.usages, active_catalog, generator)


def _from_model(
    input: ClassifyInput,
    output: ClassifyModelOutput,
    usages: Sequence[LlmUsage],
    catalog: BeatCatalog,
    rng: random.Random,
) -> ClassifyResult:
    items = [_item(entry) for entry in output.items]
    challenge = _challenge(input, items, catalog, rng)
    return _result(items, challenge, ClassificationSource.model, usages)


def _item(entry: ClassifyItemOutput) -> ClassificationItem:
    playable = entry.group is not ComplaintGroup.not_verifiable
    note = (clean_note(entry.product_mismatch_note_vi) or DEFAULT_MISMATCH_NOTE_VI) if entry.product_mismatch else None
    return ClassificationItem(
        product_id=entry.product_id,
        group=entry.group,
        wrong_item_kind=entry.wrong_item_kind,
        damage_location_vi=clean_location(entry.damage_location_vi) if playable else None,
        product_mismatch=entry.product_mismatch,
        product_mismatch_note_vi=note,
    )


def _fallback(
    input: ClassifyInput, catalog: BeatCatalog, rng: random.Random, usages: Sequence[LlmUsage]
) -> ClassifyResult:
    """Every item group (a) and nothing the model said (docs/contracts/ai.md section 3)."""
    items = [
        ClassificationItem(
            product_id=item.product_id,
            group=ComplaintGroup.physical_damage,
            wrong_item_kind=None,
            damage_location_vi=None,
            product_mismatch=False,
            product_mismatch_note_vi=None,
        )
        for item in input.items
    ]
    challenge = _challenge(input, items, catalog, rng)
    return _result(items, challenge, ClassificationSource.fallback, usages)


def _challenge(
    input: ClassifyInput, items: Sequence[ClassificationItem], catalog: BeatCatalog, rng: random.Random
) -> Challenge | None:
    """The challenge for the items of groups (a) and (b), or ``None`` when every item is group (c)."""
    names = {item.product_id: item.product_name for item in input.items}
    playable = [
        ChallengeItem(
            product_id=item.product_id,
            product_name=names[item.product_id],
            group=item.group,
            wrong_item_kind=item.wrong_item_kind,
            damage_location_vi=item.damage_location_vi,
        )
        for item in items
        if item.group is not ComplaintGroup.not_verifiable
    ]
    if not playable:
        return None
    return build_challenge(playable, order_value_vnd=input.order_value_vnd, catalog=catalog, rng=rng)


def _result(
    items: Sequence[ClassificationItem],
    challenge: Challenge | None,
    source: ClassificationSource,
    usages: Sequence[LlmUsage],
) -> ClassifyResult:
    classification = Classification(
        schema_version="1.0",
        items=list(items),
        source=source,
        prompt_version=PROMPT_VERSION,
        llm_usage=list(usages),
    )
    return ClassifyResult(schema_version="1.0", classification=classification, challenge=challenge)
