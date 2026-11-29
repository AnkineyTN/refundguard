"""The challenge tests must give the same result on every machine, whatever the developer's shell exports."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_ambient_high_value_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with the default threshold; a test that needs another value sets it itself."""
    monkeypatch.delenv("HIGH_VALUE_ORDER_VND", raising=False)
