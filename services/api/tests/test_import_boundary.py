"""AGENTS.md rule 5: only services/ai/app/llm/ may import a model-provider SDK. services/api imports none."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1] / "app"
FORBIDDEN = frozenset({"anthropic", "openai"})


def _root(module: str) -> str:
    return module.split(".")[0]


def forbidden_imports(source: str) -> list[str]:
    """Forbidden packages that `source` imports: `import x`, `from x import y`, `import_module("x")`."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names if _root(alias.name) in FORBIDDEN]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module and _root(node.module) in FORBIDDEN:
                found.append(node.module)
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            if name in {"__import__", "import_module"} and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str) and _root(first.value) in FORBIDDEN:
                    found.append(first.value)
    return found


@pytest.mark.parametrize(
    "source",
    [
        "import anthropic",
        "import anthropic.types as t",
        "from anthropic import Anthropic",
        "from anthropic.types import Message",
        "import openai",
        "from openai import OpenAI",
        "def f():\n    import openai\n",
        "import importlib\nimportlib.import_module('anthropic')",
        "__import__('openai')",
        "from importlib import import_module\nimport_module('anthropic.types')",
    ],
)
def test_scanner_flags_forbidden_imports(source: str) -> None:
    assert forbidden_imports(source) != []


@pytest.mark.parametrize(
    "source",
    [
        "import json",
        "from app.schemas import generated",
        "from . import anthropic_helpers",
        "from .anthropic import x",
        "import not_anthropic",
        "x = 'anthropic'",
    ],
)
def test_scanner_ignores_allowed_code(source: str) -> None:
    assert forbidden_imports(source) == []


def test_app_does_not_import_model_provider_sdks() -> None:
    files = sorted(APP_DIR.rglob("*.py"))
    assert len(files) >= 10, "the scan found too few files; is APP_DIR right?"
    offenders = {
        str(path.relative_to(APP_DIR)): hits
        for path in files
        if (hits := forbidden_imports(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}
