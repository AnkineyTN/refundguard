"""AGENTS.md rule 5: only ``app/llm/`` may import a model provider SDK (``anthropic``, ``openai``)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SDK_PACKAGES = frozenset({"anthropic", "openai"})
SERVICE_ROOT = Path(__file__).resolve().parents[1]  # services/ai
APP_DIR = SERVICE_ROOT / "app"
LLM_DIR = APP_DIR / "llm"
# scripts/ is scanned too: the smoke script must go through app.llm like everything else
SCANNED_DIRS = [APP_DIR, SERVICE_ROOT / "scripts"]


def sdk_imports(source: str) -> list[str]:
    """Names of provider SDKs imported anywhere in ``source``: statements, function-level and dynamic imports."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.append(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and node.args and _is_dynamic_import(node.func):
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                found.append(first.value.split(".")[0])
    return [name for name in found if name in SDK_PACKAGES]


def _is_dynamic_import(func: ast.expr) -> bool:
    if isinstance(func, ast.Name):
        return func.id in {"__import__", "import_module"}
    if isinstance(func, ast.Attribute):
        return func.attr in {"import_module", "__import__"}
    return False


def violations(scanned: list[Path], allowed: Path) -> list[str]:
    bad: list[str] = []
    for directory in scanned:
        for path in sorted(directory.rglob("*.py")):
            if allowed in path.parents:
                continue
            for name in sdk_imports(path.read_text(encoding="utf-8")):
                bad.append(f"{path.relative_to(directory.parent).as_posix()} imports {name}")
    return bad


def test_only_the_llm_package_imports_a_provider_sdk() -> None:
    assert violations(SCANNED_DIRS, LLM_DIR) == []


def test_the_scan_really_sees_the_adapters_import() -> None:
    adapter = (LLM_DIR / "anthropic_client.py").read_text(encoding="utf-8")
    assert "anthropic" in sdk_imports(adapter)


def test_the_scanned_directories_exist_and_contain_python_files() -> None:
    assert list(APP_DIR.rglob("*.py"))
    assert list((SERVICE_ROOT / "scripts").glob("*.py"))


@pytest.mark.parametrize(
    "line",
    [
        "import anthropic",
        "import anthropic.types",
        "import anthropic as a",
        "from anthropic import Anthropic",
        "from anthropic.types import Message",
        "import openai",
        "from openai import OpenAI",
        "import os, openai",
        "def f():\n    import anthropic",
        "import importlib\nimportlib.import_module('openai')",
        "from importlib import import_module\nimport_module('anthropic.types')",
        "__import__('anthropic')",
    ],
)
def test_the_scanner_flags_every_way_of_importing_a_sdk(line: str) -> None:
    assert sdk_imports(line)


@pytest.mark.parametrize(
    "line",
    [
        "import json",
        "from app.llm import anthropic_client",
        "from app.llm.anthropic_client import AnthropicClient",
        "from . import anthropic",
        "from .anthropic import x",
        "x = 'anthropic'",
        "import_module(name)",
        "# import anthropic",
    ],
)
def test_the_scanner_ignores_lookalikes(line: str) -> None:
    assert sdk_imports(line) == []


def test_violations_reports_files_outside_the_allowed_directory(tmp_path: Path) -> None:
    app = tmp_path / "app"
    (app / "llm").mkdir(parents=True)
    (app / "other" / "deep").mkdir(parents=True)
    (app / "llm" / "adapter.py").write_text("import anthropic\n", encoding="utf-8")
    (app / "llm" / "nested").mkdir()
    (app / "llm" / "nested" / "more.py").write_text("import openai\n", encoding="utf-8")
    (app / "clean.py").write_text("import json\n", encoding="utf-8")
    (app / "other" / "deep" / "leak.py").write_text("from anthropic import Anthropic\n", encoding="utf-8")
    (app / "other" / "sneaky.py").write_text("def f():\n    import openai\n", encoding="utf-8")

    assert violations([app], app / "llm") == [
        "app/other/deep/leak.py imports anthropic",
        "app/other/sneaky.py imports openai",
    ]
