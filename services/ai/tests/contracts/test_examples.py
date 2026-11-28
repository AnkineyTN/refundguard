"""The generated Pydantic models accept every valid contract example and reject the invalid ones."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas import generated

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACTS = REPO_ROOT / "contracts"
EXAMPLES = CONTRACTS / "examples"
BUNDLE = json.loads((CONTRACTS / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))
TITLES: dict[str, str] = {name: d["title"] for name, d in BUNDLE["$defs"].items() if "title" in d}

# Cross-field rules that only JSON Schema validators enforce (x-validation-only defs).
# The A2 challenge generator must enforce these in code.
AJV_ONLY = {
    "challenge.first-step-not-code",
    "challenge_step.code-kind-missing-code",
    "challenge_step.plain-kind-with-params",
}


def _examples(kind: str) -> list[Path]:
    return sorted((EXAMPLES / kind).glob("*.json"))


def _model_for(path: Path) -> type[BaseModel]:
    def_name = path.name.split(".")[0]
    model = getattr(generated, TITLES[def_name])
    assert isinstance(model, type) and issubclass(model, BaseModel), f"{TITLES[def_name]} is not a model"
    return model


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", _examples("valid"), ids=lambda p: p.stem)
def test_valid_example_parses(path: Path) -> None:
    _model_for(path).model_validate(_load(path))


@pytest.mark.parametrize(
    "path",
    [p for p in _examples("invalid") if p.stem not in AJV_ONLY],
    ids=lambda p: p.stem,
)
def test_invalid_example_rejected(path: Path) -> None:
    with pytest.raises(ValidationError):
        _model_for(path).model_validate(_load(path))


def test_ajv_only_cases_exist() -> None:
    stems = {p.stem for p in _examples("invalid")}
    assert AJV_ONLY <= stems


def test_enums_subclass_str() -> None:
    assert generated.StepKind("code_with_product") == "code_with_product"
