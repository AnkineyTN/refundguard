"""The copy of the generated models in app.schemas.generated accepts every valid contract example."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, TypeAdapter

from app.gateway import Request
from app.schemas import generated
from app.schemas.contract_json import to_contract_json
from tests.contract_schema import EXAMPLES, REPO_ROOT, TITLES, schema_errors

VALID = sorted((EXAMPLES / "valid").glob("*.json"))


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_there_are_valid_examples() -> None:
    assert len(VALID) >= 40


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_example_parses_with_the_generated_models(path: Path) -> None:
    def_name = path.name.split(".")[0]
    model = TypeAdapter(getattr(generated, TITLES[def_name])).validate_python(_load(path))
    # And the model serializes back to something the contract accepts (what the API puts on the wire).
    assert schema_errors(def_name, to_contract_json(model)) == []


def test_generated_models_are_the_same_as_the_ai_service_copy() -> None:
    """`pnpm contracts:check` keeps both copies fresh; this catches a hand edit of only one of them."""
    mine = Path(generated.__file__).read_text(encoding="utf-8")
    theirs = (REPO_ROOT / "services" / "ai" / "app" / "schemas" / "generated.py").read_text(encoding="utf-8")
    assert mine == theirs


def _model_class(path: Path) -> Any:
    return getattr(generated, TITLES[path.name.split(".")[0]])


# Every example whose type is one model class. The rest are unions such as `AiRequest`, which are not API bodies.
BODY_EXAMPLES = [p for p in VALID if isinstance(_model_class(p), type) and issubclass(_model_class(p), BaseModel)]


def test_nearly_all_examples_are_single_models() -> None:
    assert len(BODY_EXAMPLES) >= len(VALID) - 1
    assert {p.stem for p in VALID} - {p.stem for p in BODY_EXAMPLES} <= {"ai_request.classify"}


@pytest.mark.parametrize("path", BODY_EXAMPLES, ids=lambda p: p.stem)
def test_request_body_parser_accepts_every_valid_example(path: Path) -> None:
    """`Request.parse_body` is strict (no "5" for 5, no unknown keys); the contract examples must still pass it."""
    model_class = _model_class(path)
    request = Request(
        method="POST",
        path="/api/x",
        headers={"content-type": "application/json"},
        raw_body=path.read_text(encoding="utf-8"),
    )
    parsed = request.parse_body(model_class)
    assert parsed == TypeAdapter(model_class).validate_python(_load(path))
