"""The one JSON object the assistant model may answer with (docs/contracts/ai.md section 6b).

The model returns ``kind``, ``calls``, ``answer_vi``, ``cited_request_ids`` and ``drafts``. There is no ``shop_id``
and no reply text of a draft: the API fills those in. Code adds ``schema_version`` and ``llm_usage``.

The step rule (``assistant_step_rule``) is checked here, in a validator, so a step that breaks it goes through the
runner's correction round and then ``llm_bad_output``. When no tool round is left, ``AssistantFinalOutput`` also
refuses ``kind: tools`` for the same reason.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.generated import AssistantDraftRef, AssistantStepKind, AssistantToolCall, Ulid

MAX_CALLS = 3


class AssistantModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AssistantStepKind = Field(description='"tools" to ask for tool calls, "answer" to reply to the seller.')
    calls: list[AssistantToolCall] = Field(
        max_length=MAX_CALLS, description="1 to 3 tool calls when kind is tools; empty when kind is answer."
    )
    answer_vi: str | None = Field(
        max_length=2000,
        min_length=1,
        description="The Vietnamese reply when kind is answer; null when kind is tools.",
    )
    cited_request_ids: list[Ulid] = Field(
        max_length=10, description="request_id values of the requests the reply talks about; empty when kind is tools."
    )
    drafts: list[AssistantDraftRef] = Field(
        max_length=3, description="Items the seller may want a ready-made reply for; empty when kind is tools."
    )

    @model_validator(mode="after")
    def _step_rule(self) -> Self:
        if self.kind is AssistantStepKind.tools:
            if not 1 <= len(self.calls) <= MAX_CALLS:
                raise ValueError("kind tools needs 1 to 3 calls")
            if self.answer_vi is not None:
                raise ValueError("kind tools needs answer_vi to be null")
            if self.cited_request_ids or self.drafts:
                raise ValueError("kind tools needs cited_request_ids and drafts to be empty")
        else:
            if self.calls:
                raise ValueError("kind answer needs calls to be empty")
            if self.answer_vi is None:
                raise ValueError("kind answer needs answer_vi to be a string")
        return self


class AssistantFinalOutput(AssistantModelOutput):
    """The output when ``rounds_left`` is 0: the model must answer."""

    @model_validator(mode="after")
    def _must_answer(self) -> Self:
        if self.kind is AssistantStepKind.tools:
            raise ValueError("no tool round is left: kind must be answer")
        return self
