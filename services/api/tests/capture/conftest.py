"""Fixtures of the C2c tests: moto (tables, media bucket, signing key), a moving clock, the fake AI client and the
recording pipeline trigger. The two caches are cleared around each test so every test starts from fresh ones."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from app import ai_client, pipeline_trigger
from app.ai_client import FakeAiClient
from app.config import get_settings
from app.pipeline_trigger import RecordingPipelineTrigger
from tests.capture.helpers import Shop, make_shop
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
    """The tables, the bucket, the key and a clock a test can move. Tests that touch DynamoDB or S3 ask for it."""


@pytest.fixture
def fake_ai() -> FakeAiClient:
    return cast(FakeAiClient, ai_client.get_ai_client(get_settings()))


@pytest.fixture
def trigger() -> RecordingPipelineTrigger:
    return cast(RecordingPipelineTrigger, pipeline_trigger.get_pipeline_trigger(get_settings()))


@pytest.fixture
def shop() -> Shop:
    return make_shop()


def settings_env(monkeypatch: pytest.MonkeyPatch, **values: Any) -> None:
    for name, value in values.items():
        monkeypatch.setenv(name, str(value))
