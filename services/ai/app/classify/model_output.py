"""The one JSON object the classifier may answer with (docs/contracts/ai.md section 3).

For every item of the request the model returns the ``item_id`` it read, the group, the kind of wrong item,
where the damage is, and the product-mismatch flag with its note. There is deliberately no field for a beat
template, the number of beats, a time limit or a parameter: the server decides those (AGENTS.md rules 2 to 4), so
there is nothing here for an injected instruction to set. ``extra="forbid"`` also turns any field the model
invents into an invalid answer.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generated import ComplaintGroup, WrongItemKind


class ClassifyItemOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(
        max_length=3, description="The item_id of the item (i1 to i10), copied exactly from its block."
    )
    group: ComplaintGroup = Field(
        description="physical_damage, wrong_item or not_verifiable, as defined in the instructions."
    )
    wrong_item_kind: WrongItemKind | None = Field(
        description="model, color or size when the group is wrong_item and it is clear; otherwise null."
    )
    damage_location_vi: str | None = Field(
        max_length=80,
        description=(
            "Short Vietnamese noun phrase (at most 8 words) naming the defect and where it is, for example "
            "'vết mẻ ở miệng chén' or 'chỗ sai màu ở thân áo'; null when the complaint does not say where, "
            "when the whole item differs, or when the group is not_verifiable."
        ),
    )
    product_mismatch: bool = Field(description="True when the complaint cannot belong to the ordered product.")
    product_mismatch_note_vi: str | None = Field(
        max_length=160,
        description="One short Vietnamese sentence for the seller when product_mismatch is true; otherwise null.",
    )


class ClassifyModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ClassifyItemOutput] = Field(
        max_length=10, description="One entry per item of the request, in the same order, each exactly once."
    )
