"""Check dumped models against the real contract (contracts/generated/bundle.schema.json) with ``jsonschema``.

Pydantic cannot express the cross-field rules of the contract (``classification_item_rule``,
``challenge_beats_rule``), so the code that builds a ``ClassifyResult`` has to guarantee them. These helpers
are the independent check of that guarantee, and they are shared by the challenge and classify tests.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import BaseModel
from referencing import Registry, Resource

from app.challenge.builder import ChallengeItem
from app.schemas.contract_json import to_contract_json
from app.schemas.generated import ComplaintGroup, WrongItemKind

REPO_ROOT = Path(__file__).resolve().parents[4]
CONTRACTS = REPO_ROOT / "contracts"
BUNDLE = json.loads((CONTRACTS / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))
REGISTRY = Registry().with_resource("bundle.schema.json", Resource.from_contents(BUNDLE))


def contract_errors(def_name: str, data: Any) -> list[str]:
    """Every violation of ``#/$defs/<def_name>`` in the contract bundle; an empty list means valid."""
    validator = Draft202012Validator(
        {"$ref": f"bundle.schema.json#/$defs/{def_name}"},
        registry=REGISTRY,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    return [error.message for error in validator.iter_errors(data)]


def model_errors(def_name: str, model: BaseModel) -> list[str]:
    """Dump ``model`` the way the wire format needs it and check it against the contract."""
    return contract_errors(def_name, to_contract_json(model))


def load_example(kind: str, name: str) -> Any:
    return json.loads((CONTRACTS / "examples" / kind / f"{name}.json").read_text(encoding="utf-8"))


def ulid(number: int) -> str:
    """A valid ULID that differs for each ``number`` (0 to 999999)."""
    return f"01KB2Y3J6Q8W4N5T7V9X{number:06d}"


def make_items(count: int, *, kinds: dict[int, WrongItemKind] | None = None) -> list[ChallengeItem]:
    """``count`` items to photograph; the item at index ``i`` of ``kinds`` is a group (b) item of that kind."""
    kinds = kinds or {}
    return [
        ChallengeItem(
            product_id=ulid(index),
            product_name=f"Sản phẩm {index}",
            group=ComplaintGroup.wrong_item if index in kinds else ComplaintGroup.physical_damage,
            wrong_item_kind=kinds.get(index),
            damage_location_vi=f"chỗ hỏng {index}",
        )
        for index in range(count)
    ]
