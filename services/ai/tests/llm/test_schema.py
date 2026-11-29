from __future__ import annotations

import copy
from typing import Annotated, Any, Literal

import pytest
from pydantic import BaseModel, Field

from app.llm.schema import STRIPPED_KEYWORDS, to_provider_schema
from app.schemas.generated import LlmUsage

CONTRACT_KEYWORDS = [
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "pattern",
    "minItems",
    "maxItems",
    "uniqueItems",
    "prefixItems",
    "contains",
    "default",
    "examples",
    "title",
]


def schema_nodes(node: Any) -> list[dict[str, Any]]:
    """Every schema node of ``node``. Mapping keys under properties/$defs are names, not keywords."""
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        found.append(node)
        for key, value in node.items():
            if key in ("properties", "$defs", "patternProperties"):
                for sub in value.values():
                    found.extend(schema_nodes(sub))
            elif key in ("enum", "const", "required", "examples", "default"):
                continue
            else:
                found.extend(schema_nodes(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(schema_nodes(item))
    return found


def is_object(node: dict[str, Any]) -> bool:
    kind = node.get("type")
    return kind == "object" or (isinstance(kind, list) and "object" in kind) or "properties" in node


def test_the_stripped_keywords_are_exactly_the_contract_list() -> None:
    assert sorted(STRIPPED_KEYWORDS) == sorted(CONTRACT_KEYWORDS)


@pytest.mark.parametrize("keyword", CONTRACT_KEYWORDS)
def test_each_unsupported_keyword_is_removed_at_every_depth(keyword: str) -> None:
    schema = {
        keyword: "root",
        "type": "object",
        "properties": {
            "a": {keyword: "nested", "type": "string"},
            "b": {"type": "array", "items": {keyword: "item", "type": "integer"}},
            "c": {"anyOf": [{keyword: "branch", "type": "string"}, {"type": "null"}]},
        },
        "$defs": {"D": {keyword: "def", "type": "object", "properties": {}}},
    }
    cleaned = to_provider_schema(schema)
    for node in schema_nodes(cleaned):
        assert keyword not in node


def test_every_object_gets_additional_properties_false() -> None:
    schema = {
        "type": "object",
        "properties": {
            "inner": {"type": "object", "properties": {"x": {"type": "integer"}}},
            "list": {"type": "array", "items": {"type": "object", "properties": {"y": {"type": "string"}}}},
            "either": {"anyOf": [{"$ref": "#/$defs/Def"}, {"type": "null"}]},
            "nullable_object": {"type": ["object", "null"], "properties": {"z": {"type": "string"}}},
        },
        "$defs": {"Def": {"type": "object", "properties": {"d": {"type": "string"}}}},
    }
    cleaned = to_provider_schema(schema)
    objects = [node for node in schema_nodes(cleaned) if is_object(node)]
    assert len(objects) == 5
    assert all(node["additionalProperties"] is False for node in objects)


def test_existing_additional_properties_value_is_replaced_by_false() -> None:
    cleaned = to_provider_schema({"type": "object", "properties": {}, "additionalProperties": True})
    assert cleaned["additionalProperties"] is False


def test_supported_keywords_are_kept() -> None:
    schema = {
        "type": "object",
        "description": "root",
        "properties": {
            "kind": {"type": "string", "enum": ["a", "b"], "description": "the kind"},
            "fixed": {"const": "x"},
            "when": {"type": "string", "format": "date-time"},
            "maybe": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            "ref": {"$ref": "#/$defs/Thing"},
        },
        "required": ["kind"],
        "$defs": {"Thing": {"type": "string", "enum": ["t"]}},
    }
    cleaned = to_provider_schema(schema)
    assert cleaned["description"] == "root"
    assert cleaned["required"] == ["kind"]
    assert cleaned["properties"]["kind"] == {"type": "string", "enum": ["a", "b"], "description": "the kind"}
    assert cleaned["properties"]["fixed"] == {"const": "x"}
    assert cleaned["properties"]["when"]["format"] == "date-time"
    assert cleaned["properties"]["maybe"] == {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    assert cleaned["properties"]["ref"] == {"$ref": "#/$defs/Thing"}
    assert cleaned["$defs"] == {"Thing": {"type": "string", "enum": ["t"]}}


def test_property_names_that_look_like_keywords_survive() -> None:
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "title": "Title"},
            "default": {"type": "string"},
            "pattern": {"type": "string"},
            "minimum": {"type": "integer", "minimum": 0},
        },
        "required": ["title", "default", "pattern", "minimum"],
        "$defs": {"title": {"type": "string", "enum": ["pattern", "default"]}},
    }
    cleaned = to_provider_schema(schema)
    assert set(cleaned["properties"]) == {"title", "default", "pattern", "minimum"}
    assert cleaned["properties"]["title"] == {"type": "string"}
    assert cleaned["properties"]["minimum"] == {"type": "integer"}
    assert cleaned["required"] == ["title", "default", "pattern", "minimum"]
    assert cleaned["$defs"]["title"] == {"type": "string", "enum": ["pattern", "default"]}


def test_enum_and_const_values_are_data_and_never_rewritten() -> None:
    schema = {"type": "object", "properties": {"x": {"enum": [{"type": "object", "title": "t"}]}}}
    cleaned = to_provider_schema(schema)
    assert cleaned["properties"]["x"]["enum"] == [{"type": "object", "title": "t"}]


def test_input_schema_is_not_modified_and_output_does_not_alias_it() -> None:
    schema = {
        "title": "Root",
        "type": "object",
        "properties": {"n": {"type": "integer", "minimum": 1, "default": 3, "enum": [1, 2, 3]}},
        "required": ["n"],
    }
    snapshot = copy.deepcopy(schema)
    cleaned = to_provider_schema(schema)
    assert schema == snapshot
    cleaned["properties"]["n"]["enum"].append(99)
    cleaned["required"].append("zzz")
    assert schema == snapshot


class Part(BaseModel):
    name: str = Field(min_length=1, max_length=20, pattern=r"^[a-z]+$", description="part name")
    count: int = Field(default=1, ge=0, le=10)


class Report(BaseModel):
    verdict: Literal["ok", "bad"]
    score: Annotated[float, Field(ge=0, le=100)]
    parts: list[Part] = Field(min_length=1, max_length=5)
    note: str | None = Field(default=None, examples=["n"])


def test_real_pydantic_model_schema_is_cleaned() -> None:
    raw_schema = Report.model_json_schema()
    snapshot = copy.deepcopy(raw_schema)
    cleaned = to_provider_schema(raw_schema)
    assert raw_schema == snapshot
    for node in schema_nodes(cleaned):
        assert not set(node) & set(CONTRACT_KEYWORDS), node
    assert all(node["additionalProperties"] is False for node in schema_nodes(cleaned) if is_object(node))
    assert cleaned["properties"]["parts"]["items"] == {"$ref": "#/$defs/Part"}
    assert cleaned["$defs"]["Part"]["properties"]["name"] == {"type": "string", "description": "part name"}
    assert cleaned["properties"]["verdict"] == {"type": "string", "enum": ["ok", "bad"]}


def test_generated_contract_model_schema_is_cleaned() -> None:
    cleaned = to_provider_schema(LlmUsage.model_json_schema())
    for node in schema_nodes(cleaned):
        assert not set(node) & set(CONTRACT_KEYWORDS), node
    assert cleaned["additionalProperties"] is False
    assert "model" in cleaned["properties"]
