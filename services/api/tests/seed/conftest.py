"""Fixtures of the seed tests (C5): the environment of the script, 3 reference JPEGs and the example manifest.

The script reads its configuration from the environment like `ApiFunction`; moto answers for DynamoDB, S3 and SSM.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.seed import helpers

JPEG = b"\xff\xd8\xff\xe0 a tiny test jpeg \xff\xd9"


@pytest.fixture(autouse=True)
def _seed_env(monkeypatch: pytest.MonkeyPatch, tables: list[str], media_bucket: str, session_key: bytes) -> None:
    """Tables, bucket and signing key exist in moto; the trial phones and password are set."""
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://demo.example.net")
    monkeypatch.setenv("TRIAL_PHONES", ",".join(helpers.PHONES))
    monkeypatch.setenv("TRIAL_ACCOUNT_PASSWORD", helpers.PASSWORD)


@pytest.fixture
def references(tmp_path: Path) -> Path:
    folder = tmp_path / "references"
    folder.mkdir()
    for name in ("1-coc.jpg", "2-binh-nuoc.jpg", "3-so-tay.jpg"):
        (folder / name).write_bytes(JPEG)
    return folder


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    """The example manifest of infra/seed, copied next to the 3 frame files it names."""
    folder = tmp_path / "manifest"
    (folder / "frames").mkdir(parents=True)
    for name in ("overview", "closeup", "rotate"):
        (folder / "frames" / f"{name}.jpg").write_bytes(JPEG)
    target = folder / "requests.jsonl"
    shutil.copy(helpers.EXAMPLE_MANIFEST, target)
    return target
