"""Models built or parsed in Python must serialize to JSON the contract (and so the BFF's ajv) accepts."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from app.schemas import generated
from app.schemas.contract_json import to_contract_json

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACTS = REPO_ROOT / "contracts"
BUNDLE = json.loads((CONTRACTS / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))
REGISTRY = Registry().with_resource("bundle.schema.json", Resource.from_contents(BUNDLE))
TITLES: dict[str, str] = {name: d["title"] for name, d in BUNDLE["$defs"].items() if "title" in d}


def _errors(def_name: str, data: Any) -> list[str]:
    validator = Draft202012Validator(
        {"$ref": f"bundle.schema.json#/$defs/{def_name}"},
        registry=REGISTRY,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    return [e.message for e in validator.iter_errors(data)]


def test_built_step_omits_unset_params() -> None:
    step = generated.ChallengeStep(
        index=1,
        kind=generated.StepKind.fingers_at_defect,
        instruction_vi="Giơ 3 ngón tay ngay cạnh chỗ bị lỗi và chụp.",
        params=generated.StepParams(fingers=3),
        time_limit_s=20,
    )
    data = to_contract_json(step)
    assert data["params"] == {"fingers": 3}
    assert _errors("challenge_step", data) == []


def test_keeps_required_nullable_fields() -> None:
    result = generated.CheckStepResult.model_validate(
        json.loads((CONTRACTS / "examples" / "valid" / "check_step_result.docs.json").read_text(encoding="utf-8"))
    )
    data = to_contract_json(result)
    assert data["hint_code"] is None
    assert _errors("check_step_result", data) == []


@pytest.mark.parametrize("path", sorted((CONTRACTS / "examples" / "valid").glob("*.json")), ids=lambda p: p.stem)
def test_valid_example_round_trips(path: Path) -> None:
    def_name = path.name.split(".")[0]
    model = getattr(generated, TITLES[def_name]).model_validate(json.loads(path.read_text(encoding="utf-8")))
    assert _errors(def_name, to_contract_json(model)) == []
