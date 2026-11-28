"""Check data against the shared contract (contracts/generated/bundle.schema.json) with jsonschema."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = REPO_ROOT / "contracts"
EXAMPLES = CONTRACTS / "examples"
BUNDLE = json.loads((CONTRACTS / "generated" / "bundle.schema.json").read_text(encoding="utf-8"))
REGISTRY = Registry().with_resource("bundle.schema.json", Resource.from_contents(BUNDLE))

# $defs name -> generated model class name, e.g. "shop_public" -> "ShopPublic".
TITLES: dict[str, str] = {name: d["title"] for name, d in BUNDLE["$defs"].items() if "title" in d}


def schema_errors(def_name: str, data: Any) -> list[str]:
    validator = Draft202012Validator(
        {"$ref": f"bundle.schema.json#/$defs/{def_name}"},
        registry=REGISTRY,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message}" for e in validator.iter_errors(data)]


def assert_matches_schema(def_name: str, data: Any) -> None:
    errors = schema_errors(def_name, data)
    assert errors == [], f"does not match #/$defs/{def_name}: {errors}"
