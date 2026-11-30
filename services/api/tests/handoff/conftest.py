"""Fixtures of the C2d tests: moto (tables, media bucket, signing key), a moving clock, and fresh AI and pipeline clients."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app import ai_client, pipeline_trigger
from tests.fake_clock import FakeClock


@pytest.fixture(autouse=True)
def _fresh_clients() -> Iterator[None]:
    ai_client.reset_cache()
    pipeline_trigger.reset_cache()
    yield
    ai_client.reset_cache()
    pipeline_trigger.reset_cache()


@pytest.fixture
def _moto(tables: list[str], session_key: bytes, media_bucket: str, fake_clock: FakeClock) -> None:
    """The tables, the bucket, the key and a clock a test can move."""
