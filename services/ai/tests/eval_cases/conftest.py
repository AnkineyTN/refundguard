"""The eval_cases tests must give the same result on every machine, whatever the developer's shell exports."""

from __future__ import annotations

import os

import pytest

AMBIENT_PREFIXES = ("LLM_", "TK_ANTHROPIC_", "ANTHROPIC_", "FAKE_LLM_")


@pytest.fixture(autouse=True)
def _scrub_ambient_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [name for name in os.environ if name.startswith(AMBIENT_PREFIXES)]:
        monkeypatch.delenv(name)
