"""The generated Pydantic models accept every valid contract example and the rules they can express."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas import generated

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACTS = REPO_ROOT / "contracts"
EXAMPLES = CONTRACTS / "examples"
BUNDLE = json.loads((CONTRACTS / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))
TITLES: dict[str, str] = {name: d["title"] for name, d in BUNDLE["$defs"].items() if "title" in d}

# Every invalid example breaks a rule that only JSON Schema validators enforce: a cross-field rule in an
# x-validation-only def, or uniqueItems, which datamodel-codegen drops. Pydantic accepts them, so the code
# that produces or receives the payload must enforce these rules: classification -> A2, challenge -> A2,
# verdict -> A4.
AJV_ONLY = {
    "classification.not-verifiable-with-kind",
    "challenge.beats-out-of-order",
    "verdict.duplicate-signal-key",
    "verdict.trusted-with-challenge-failed",
    # minProperties is not carried over to Pydantic: the route of PATCH /api/seller/products checks it (C2e).
    "product_update_request.empty",
    # The rules of the extra beat (A7a1) are cross-field rules in x-validation-only defs: ExtraBeatResult -> A7a2,
    # BeatTemplate (catalog) -> A7a2.
    "extra_beat_result.ok-without-beat",
    "extra_beat_result.not-ok-with-beat",
    "beat_template.extra-without-target-signal",
    "beat_template.closeup-with-target-signal",
    # The rules of the seller's assistant (B6a1) are cross-field rules in x-validation-only defs: AssistantStep and
    # AssistantToolResult -> B6a2 (the AI package builds the step), B6a3 (the API builds the tool results).
    "assistant_step.tools-with-answer",
    "assistant_step.answer-with-calls",
    "assistant_tool_result.data-wrong-shape",
    "assistant_get_request_data.found-without-request",
}

# Invalid examples whose rule Pydantic does enforce (range, extra="forbid"): both validators reject them.
PYDANTIC_REJECTS = {
    "order_create_request.quantity-100",
    "order_create_request.quantity-zero",
    "order_update_request.with-order-code",
}


def _examples(kind: str) -> list[Path]:
    return sorted((EXAMPLES / kind).glob("*.json"))


def _adapter(path: Path) -> TypeAdapter[Any]:
    def_name = path.name.split(".")[0]
    return TypeAdapter(getattr(generated, TITLES[def_name]))


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", _examples("valid"), ids=lambda p: p.stem)
def test_valid_example_parses(path: Path) -> None:
    _adapter(path).validate_python(_load(path))


def test_invalid_examples_are_the_ajv_only_cases() -> None:
    assert {p.stem for p in _examples("invalid")} == AJV_ONLY | PYDANTIC_REJECTS


@pytest.mark.parametrize("path", [p for p in _examples("invalid") if p.stem in AJV_ONLY], ids=lambda p: p.stem)
def test_ajv_only_case_passes_pydantic(path: Path) -> None:
    """Documents the gap: these must be rejected by the producing code, not by the model classes."""
    _adapter(path).validate_python(_load(path))


@pytest.mark.parametrize("path", [p for p in _examples("invalid") if p.stem in PYDANTIC_REJECTS], ids=lambda p: p.stem)
def test_range_and_extra_key_cases_are_rejected_by_pydantic(path: Path) -> None:
    with pytest.raises(ValidationError):
        _adapter(path).validate_python(_load(path))


def test_unknown_key_rejected() -> None:
    meta = _load(EXAMPLES / "valid" / "beat_complete_request.docs.json")["capture_meta"]
    with pytest.raises(ValidationError):
        generated.CaptureMeta.model_validate({**meta, "hiddenCount": 0})


def test_naive_datetime_rejected() -> None:
    meta = _load(EXAMPLES / "valid" / "beat_complete_request.docs.json")["capture_meta"]
    with pytest.raises(ValidationError):
        generated.CaptureMeta.model_validate({**meta, "beat_shown_at_client": "2026-11-29T08:02:00"})


def test_primitive_aliases_are_plain_values() -> None:
    """--use-type-alias: list items and nullable fields are plain str/int, not RootModel wrappers."""
    result = generated.ClassifyResult.model_validate(_load(EXAMPLES / "valid" / "classify_result.physical-damage.json"))
    assert result.challenge is not None
    first = result.challenge.beats[0].item_ids[0]
    assert type(first) is str
    assert first == result.classification.items[0].item_id


def test_enums_subclass_str() -> None:
    assert generated.ComplaintGroup("physical_damage") == "physical_damage"
    assert generated.SignalStatus.pass_ == "pass"
