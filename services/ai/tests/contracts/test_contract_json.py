"""Models built or parsed in Python must serialize to JSON that the contract (and so ajv) accepts."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter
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


def test_built_variant_omits_unset_params() -> None:
    variant = generated.BeatVariant(
        attempt=1,
        params=generated.BeatParams(fingers=3, hand_side=generated.HandSide.left),
        instruction_vi="Giơ 3 ngón tay bên trái sản phẩm, để thấy toàn bộ sản phẩm trong khung.",
    )
    data = to_contract_json(variant)
    assert data["params"] == {"fingers": 3, "hand_side": "left"}
    assert _errors("beat_variant", data) == []


def test_keeps_required_nullable_fields() -> None:
    result = generated.BeatCheckResult.model_validate(
        json.loads((CONTRACTS / "examples" / "valid" / "beat_check_result.pass.json").read_text(encoding="utf-8"))
    )
    data = to_contract_json(result)
    assert data["hint_code"] is None
    assert data["observations"]["code_read"] is None
    assert _errors("beat_check_result", data) == []


@pytest.mark.parametrize("path", sorted((CONTRACTS / "examples" / "valid").glob("*.json")), ids=lambda p: p.stem)
def test_valid_example_round_trips(path: Path) -> None:
    def_name = path.name.split(".")[0]
    model = TypeAdapter(getattr(generated, TITLES[def_name])).validate_python(
        json.loads(path.read_text(encoding="utf-8"))
    )
    assert _errors(def_name, to_contract_json(model)) == []
