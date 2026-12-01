"""Fixtures of the export tests (A6b2): moto, the fake AI client, and a stage with the data of a day of capture."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest

from app import ai_client, db, pipeline_trigger
from app.ai_client import FakeAiClient
from app.config import get_settings
from tests.capture.helpers import Started
from tests.eval_export.helpers import Stage, assess, request_for
from tests.fake_clock import START, FakeClock
from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, make_seller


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


@pytest.fixture
def fake_ai() -> FakeAiClient:
    client = ai_client.get_ai_client(get_settings())
    assert isinstance(client, FakeAiClient)
    return client


@pytest.fixture
def stage(_moto: None, fake_ai: FakeAiClient, fake_clock: FakeClock) -> Stage:
    """The first shop captured, on 2026-11-29: A03 (a pause of 7.5 s before its verdict), B04 (two lines), C12, D07
    and X99 (not a case code). A09 was made two days earlier. The capture session of A06 is gone and the `ttl` of
    the one of D12 is past. A05 belongs to another shop. The clock ends an hour after the capture."""
    mine: Seller = make_seller()
    other = make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD)
    started: dict[str, Started] = {}

    fake_clock.advance(-2 * 24 * 3600)
    started["A09"] = request_for(mine, "A09", ["Cốc gốm men lam"])
    assess(started["A09"])
    fake_clock.current = START

    started["A03"] = request_for(mine, "A03", ["Cốc gốm men lam"])
    fake_clock.advance(7.5)  # between the last frame and the verdict
    assess(started["A03"])
    fake_clock.advance(60)
    for code, names in (
        ("B04", ["Bát sứ trắng", "Đĩa gốm"]),
        ("C12", ["Bình hoa"]),
        ("D07", ["Lọ sứ"]),
        ("X99", ["Ly thủy tinh"]),
        ("A06", ["Chén trà"]),
        ("D12", ["Khay gỗ"]),
    ):
        started[code] = request_for(mine, code, names)
        assess(started[code])
        fake_clock.advance(1)  # a ULID sorts by its millisecond: `start` finds "the newest request" by it
    db.table("capture_sessions").delete_item(Key={"request_id": started["A06"].request_id})
    db.table("capture_sessions").update_item(
        Key={"request_id": started["D12"].request_id},
        UpdateExpression="SET #t = :past",
        ExpressionAttributeNames={"#t": "ttl"},
        ExpressionAttributeValues={":past": int(START.timestamp()) - 1},
    )
    started["A05"] = request_for(other, "A05", ["Cốc gốm men lam"])
    assess(started["A05"])

    fake_clock.current = START + timedelta(hours=1)
    return Stage(mine, other, started, fake_clock)
