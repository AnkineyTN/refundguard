"""Serialize contract models to JSON-compatible dicts that match contracts/*.schema.json."""

from typing import Any

from pydantic import BaseModel


def to_contract_json(model: BaseModel) -> dict[str, Any]:
    """Dump a contract model for the wire.

    Optional fields left unset are omitted (the schemas declare them optional but not
    nullable, e.g. StepParams.code), while explicitly set nulls on required nullable
    fields (e.g. CheckStepResult.hint_code) are kept. Use this — or the FastAPI route
    option `response_model_exclude_unset=True` — never a plain `model_dump()` or
    `exclude_none=True`.
    """
    return model.model_dump(mode="json", exclude_unset=True)
