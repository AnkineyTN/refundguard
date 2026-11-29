"""Clean a Pydantic JSON Schema for the provider's structured outputs (docs/contracts/llm.md section 4).

Structured outputs reject a number of validation keywords, so they are dropped here and the runner
validates the answer again with Pydantic. Every object is closed with ``additionalProperties: false``.

The walk is schema-aware. A property called ``title`` or ``default`` is a name, not a keyword, and
the values of ``enum``, ``const`` and ``required`` are data: none of them may be touched.
"""

from __future__ import annotations

import copy
from typing import Any

STRIPPED_KEYWORDS: frozenset[str] = frozenset(
    {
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
    }
)

# Keywords whose value is a mapping from a name to a sub-schema.
_SCHEMA_MAPS = ("properties", "$defs", "definitions", "patternProperties", "dependentSchemas")
# Keywords whose value is a list of sub-schemas.
_SCHEMA_LISTS = ("anyOf", "allOf", "oneOf")
# Keywords whose value is a single sub-schema (``items`` may also be a list in older drafts).
_SCHEMA_SINGLES = ("items", "not", "if", "then", "else", "propertyNames", "unevaluatedItems", "unevaluatedProperties")


def to_provider_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """A cleaned deep copy of ``schema``. The argument is never modified."""
    return _clean_schema(schema)


def _clean_any(node: Any) -> Any:
    # A sub-schema is a dict; anything else (a boolean schema, plain data) is copied untouched.
    return _clean_schema(node) if isinstance(node, dict) else copy.deepcopy(node)


def _clean_schema(node: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in node.items():
        if key in STRIPPED_KEYWORDS:
            continue
        if key in _SCHEMA_MAPS and isinstance(value, dict):
            result[key] = {name: _clean_any(sub) for name, sub in value.items()}
        elif key in _SCHEMA_LISTS and isinstance(value, list):
            result[key] = [_clean_any(sub) for sub in value]
        elif key in _SCHEMA_SINGLES:
            result[key] = [_clean_any(sub) for sub in value] if isinstance(value, list) else _clean_any(value)
        else:
            result[key] = copy.deepcopy(value)
    if _is_object(node):
        result["additionalProperties"] = False
    return result


def _is_object(node: dict[str, Any]) -> bool:
    kind = node.get("type")
    return kind == "object" or (isinstance(kind, list) and "object" in kind) or "properties" in node
