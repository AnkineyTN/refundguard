"""check_beat(): check one attempt at a beat (task A3; docs/contracts/ai.md section 5).

One call to the fast model looks at the middle and last frames of the attempt, plus the frame to compare with, and
returns ``BeatObservations``. Code does the rest: the outcome (``rules.decide``), the hint code and its fixed
Vietnamese sentence (``hints``) and the best frame.

Unlike ``classify``, an error of the model is not hidden: it is raised as ``BeatCheckError`` with the code of the
error and the usage of every attempt. The API then does not count the attempt (docs/contracts/ai.md section 2).
An answer that lacks the ``frame_quality`` of a frame it was given is also an error (``llm_bad_output``).
"""

from __future__ import annotations

from app.challenge.catalog import load_catalog
from app.check_beat.errors import BeatCheckError
from app.check_beat.frames import FrameReader, load_images
from app.check_beat.hints import hint_text
from app.check_beat.prompt import PROMPT_VERSION, build_system_prompt, build_user_text
from app.check_beat.rules import best_frame, decide
from app.llm.errors import LLMError
from app.llm.runner import LLMRunner
from app.schemas.generated import (
    AiErrorCode,
    BeatCatalog,
    BeatCheckInput,
    BeatCheckResult,
    BeatObservations,
    BeatRole,
    BeatTemplate,
    LlmTask,
)


def check_beat(
    beat_input: BeatCheckInput,
    runner: LLMRunner,
    *,
    images: FrameReader,
    catalog: BeatCatalog | None = None,
) -> BeatCheckResult:
    """Check one attempt. ``catalog`` defaults to ``catalog.json``.

    Raises ``BeatCheckError`` for an unknown template or one of another role, an input that does not fit its role,
    a frame that cannot be read, or a model error (``code`` and ``usages`` are those of the model error).
    All of these but the last are found before the model is paid for.
    """
    template = _template(beat_input, catalog if catalog is not None else load_catalog())
    _check_input(beat_input, template)
    frames = load_images(beat_input, images)

    try:
        answer = runner.run(
            task=LlmTask.check_beat,
            output_model=BeatObservations,
            system=build_system_prompt(),
            user_text=build_user_text(beat_input, template.must_see_en, frames.names),
            images=frames.images,
        )
    except LLMError as error:
        raise BeatCheckError(error.code, error.message, usages=error.usages) from error

    sent = len(frames.frame_indexes)
    observed = answer.output
    if len(observed.frame_quality) > sent:  # the model described the compare image too: keep the frames it was given
        observed = observed.model_copy(update={"frame_quality": observed.frame_quality[:sent]})
    if len(observed.frame_quality) < sent:
        # An answer that skips a frame is a bad answer, not a result: the API does not count the attempt.
        raise BeatCheckError(
            AiErrorCode.llm_bad_output,
            "the model did not describe the quality of every frame",
            usages=answer.usages,
        )
    decision = decide(beat_input, observed, sent_frames=sent, random_params=template.random_params)
    return BeatCheckResult(
        schema_version="1.0",
        outcome=decision.outcome,
        observations=observed,
        hint_code=decision.hint_code,
        hint_vi=hint_text(decision.hint_code) if decision.hint_code is not None else None,
        best_frame_index=best_frame(observed.frame_quality, frames.frame_indexes),
        prompt_version=PROMPT_VERSION,
        llm_usage=answer.usages,
    )


def _template(beat_input: BeatCheckInput, catalog: BeatCatalog) -> BeatTemplate:
    for template in catalog.templates:
        if template.id == beat_input.template_id:
            if template.role is not beat_input.role:
                raise BeatCheckError(
                    AiErrorCode.bad_input,
                    f"template {template.id} is for role {template.role.value}, not {beat_input.role.value}",
                )
            return template
    raise BeatCheckError(AiErrorCode.bad_input, f"unknown template_id {beat_input.template_id}")


def _check_input(beat_input: BeatCheckInput, template: BeatTemplate) -> None:
    """The parameters and units the role needs; a missing one is a bug of the caller, found before any model call."""
    params = beat_input.params
    missing: list[str] = []
    if beat_input.role is BeatRole.overview:
        missing = [
            name for name, value in (("fingers", params.fingers), ("hand_side", params.hand_side)) if value is None
        ]
    elif beat_input.role is BeatRole.closeup:
        missing = ["point_from"] if params.point_from is None else []
    elif beat_input.role is BeatRole.rotate:
        missing = ["rotate"] if params.rotate is None else []
    elif beat_input.role is BeatRole.extra:
        # The checks follow what the template draws, so each of those parameters must have come with the attempt.
        missing = [key.value for key in template.random_params if getattr(params, key.value) is None]
    if missing:
        raise BeatCheckError(
            AiErrorCode.bad_input, f"params of a {beat_input.role.value} beat lack: {', '.join(missing)}"
        )
    if beat_input.role is not BeatRole.overview and len(beat_input.items) != 1:
        raise BeatCheckError(AiErrorCode.bad_input, f"a {beat_input.role.value} beat needs exactly one item")
    if len({item.item_id for item in beat_input.items}) != len(beat_input.items):
        raise BeatCheckError(AiErrorCode.bad_input, "an item_id appears twice in the items of a beat")
