"""Fixtures of the A7a3 tests (the extra beat): moto, a clock a test can move, the fake AI client, the recording
pipeline trigger, and `EXTRA_BEAT_ENABLED=true`. Tests that need the switch off set it back themselves."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

import pytest

from app import ai_client, pipeline_trigger
from app.ai_client import FakeAiClient
from app.config import get_settings
from app.pipeline_trigger import RecordingPipelineTrigger
from tests.fake_clock import FakeClock


@pytest.fixture(autouse=True)
def _fresh_clients() -> Iterator[None]:
    ai_client.reset_cache()
    pipeline_trigger.reset_cache()
    yield
    ai_client.reset_cache()
    pipeline_trigger.reset_cache()


@pytest.fixture(autouse=True)
def _extra_beat_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXTRA_BEAT_ENABLED", "true")


@pytest.fixture
def _moto(tables: list[str], session_key: bytes, media_bucket: str, fake_clock: FakeClock) -> None:
    """The tables, the bucket, the key and a clock a test can move."""


@pytest.fixture
def fake_ai() -> FakeAiClient:
    return cast(FakeAiClient, ai_client.get_ai_client(get_settings()))


@pytest.fixture
def trigger() -> RecordingPipelineTrigger:
    return cast(RecordingPipelineTrigger, pipeline_trigger.get_pipeline_trigger(get_settings()))
