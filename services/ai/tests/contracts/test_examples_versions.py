"""The valid contract examples carry the versions of the code that is running now.

The documents quote these examples (the technical slides too), so an example that still says `catalog-2026-11-30`
after the catalog moved on would put a wrong version in front of a reader. Change the catalog or a prompt, and this
test says which examples to update.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.assess.prompt import PROMPT_VERSION as ASSESS_PROMPT_VERSION
from app.challenge import catalog as catalog_module
from app.check_beat.prompt import PROMPT_VERSION as CHECK_BEAT_PROMPT_VERSION
from app.classify.prompt import PROMPT_VERSION as CLASSIFY_PROMPT_VERSION

REPO_ROOT = Path(__file__).resolve().parents[4]
VALID_EXAMPLES = sorted((REPO_ROOT / "contracts" / "examples" / "valid").glob("*.json"))
CATALOG_JSON = REPO_ROOT / "services" / "ai" / "app" / "challenge" / "catalog.json"

# Prompt family (the text before the `-v<N>`) -> version the code has now. `assistant` and `extra_beat` never
# appear in an example: `AssistantStep` has no `prompt_version` and `extra_beat` has no prompt.
PROMPT_VERSIONS = {
    "classify": CLASSIFY_PROMPT_VERSION,
    "check-beat": CHECK_BEAT_PROMPT_VERSION,
    "assess": ASSESS_PROMPT_VERSION,
}


def _values_of(node: Any, key: str) -> Iterator[str]:
    """Every string value stored under `key`, at any depth."""
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key and isinstance(value, str):
                yield value
            else:
                yield from _values_of(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from _values_of(value, key)


def _catalog_version() -> str:
    version = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))["catalog_version"]
    assert isinstance(version, str)
    return version


def test_the_examples_directory_is_found() -> None:
    assert VALID_EXAMPLES, "no valid example found: REPO_ROOT is wrong"
    assert CATALOG_JSON.is_file()


def test_the_loaded_catalog_is_the_file_the_examples_are_compared_with() -> None:
    assert catalog_module.load_catalog().catalog_version == _catalog_version()


@pytest.mark.parametrize("path", VALID_EXAMPLES, ids=lambda path: path.name)
def test_example_catalog_version_is_the_current_one(path: Path) -> None:
    found = set(_values_of(json.loads(path.read_text(encoding="utf-8")), "catalog_version"))
    assert found <= {_catalog_version()}, f"{path.name} has {sorted(found)}; catalog.json says {_catalog_version()}"


@pytest.mark.parametrize("path", VALID_EXAMPLES, ids=lambda path: path.name)
def test_example_prompt_version_is_the_current_one(path: Path) -> None:
    for found in _values_of(json.loads(path.read_text(encoding="utf-8")), "prompt_version"):
        family = found.rsplit("-v", 1)[0]
        assert family in PROMPT_VERSIONS, f"{path.name}: unknown prompt family in {found!r}"
        assert found == PROMPT_VERSIONS[family], f"{path.name} has {found!r}; the code has {PROMPT_VERSIONS[family]!r}"
