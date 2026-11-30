"""The entrypoint tests give the same result on every machine and can never reach a real AWS account."""

from __future__ import annotations

import os

import pytest

AMBIENT_PREFIXES = ("LLM_", "TK_ANTHROPIC_", "ANTHROPIC_", "FAKE_LLM_", "AWS_", "MEDIA_BUCKET", "HIGH_VALUE_")


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [name for name in os.environ if name.startswith(AMBIENT_PREFIXES)]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-2")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
