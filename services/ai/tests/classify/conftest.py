"""The classify tests must give the same result on every machine, whatever the developer's shell exports."""

from __future__ import annotations

import os

import pytest

# Everything the LLM layer, the SDK or the challenge builder reads from the process environment.
AMBIENT_PREFIXES = ("LLM_", "TK_ANTHROPIC_", "ANTHROPIC_", "FAKE_LLM_", "HIGH_VALUE_ORDER_VND")


@pytest.fixture(autouse=True)
def _scrub_ambient_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test without LLM settings, keys or the high-value threshold; a test sets what it needs."""
    for name in [name for name in os.environ if name.startswith(AMBIENT_PREFIXES)]:
        monkeypatch.delenv(name)
