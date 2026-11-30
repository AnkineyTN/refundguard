"""What the assessment model returns: observations only (AGENTS.md rules 2 and 3).

There is no score, no label and no verdict in here. Each question is answered with ``yes``, ``no`` or
``unclear`` and a Vietnamese sentence; code turns the answers into signal statuses, score and label.
Every object forbids extra keys and there is no free-form dict, so the schema survives ``to_provider_schema``.

That function drops ``pattern``, ``maxItems`` and the length limits, so this model does not rely on them: the grid
cell is an enum, any number of references is accepted and any length of text is accepted. Code drops the
references it cannot use, keeps at most 6 and cuts long text.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generated import ImageSlot


class Answer(StrEnum):
    yes = "yes"
    no = "no"
    unclear = "unclear"


class Cell(StrEnum):
    """A cell of the 4x4 grid: column A-D from left to right, row 1-4 from top to bottom."""

    A1 = "A1"
    A2 = "A2"
    A3 = "A3"
    A4 = "A4"
    B1 = "B1"
    B2 = "B2"
    B3 = "B3"
    B4 = "B4"
    C1 = "C1"
    C2 = "C2"
    C3 = "C3"
    C4 = "C4"
    D1 = "D1"
    D2 = "D2"
    D3 = "D3"
    D4 = "D4"


class ObservedRef(BaseModel):
    """Where in which image the evidence is."""

    model_config = ConfigDict(extra="forbid")

    image: ImageSlot
    cell: Cell


class ObservedSignal(BaseModel):
    """One question and the model's answer."""

    model_config = ConfigDict(extra="forbid")

    answer: Answer
    explanation_vi: str = Field(..., description="What you see, in Vietnamese, at most 2 short sentences.")
    grid_refs: list[ObservedRef] = Field(
        ..., description="Image names and grid cells (A1-D4) where the evidence is; at most 6, may be empty."
    )


class AssessObservations(BaseModel):
    """Output model of the assess task."""

    model_config = ConfigDict(extra="forbid")

    same_object: ObservedSignal
    damage_consistency: ObservedSignal
    reference_match: ObservedSignal
    claim_match: ObservedSignal
    same_unit_as_sibling: ObservedSignal | None = Field(
        ...,
        description=(
            "Only when sibling_1..sibling_3 images were sent: is the closeup of this unit the same single physical "
            "object as the item in any sibling image? Otherwise null."
        ),
    )
    screen_or_print_visible: bool = Field(
        ..., description="A screen bezel, moire, glare or print edge suggests a photo of a photo."
    )
    summary_vi: str = Field(
        ..., description="Neutral description of what the images show, in Vietnamese, at most 2 sentences."
    )
    damage_description_vi: str | None = Field(
        ..., description="The damage, or the difference from the reference images, in Vietnamese."
    )
