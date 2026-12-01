"""Builders of the export tests (A6b2): requests made through the real buyer flow and the real pipeline."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import pipeline
from tests.capture.helpers import Shop, Started, play_all, start
from tests.catalog_helpers import add_order, add_product
from tests.fake_clock import FakeClock
from tests.seller_helpers import Seller

BUYER_NAME = "Trần Văn Minh"  # what tests/capture/helpers.py `request_body` sends
BUYER_EMAIL = "minh.tran@example.com"
COMPLAINT = "Sản phẩm bị mẻ miệng khi nhận hàng."


@dataclass
class Stage:
    """Two shops and the requests of the first one, by order code. `clock` stands at the time of the export."""

    mine: Seller
    other: Seller
    started: dict[str, Started]
    clock: FakeClock


def request_for(seller: Seller, order_code: str, names: list[str]) -> Started:
    """An order of `names` in the shop of `seller`, a request for all its lines, every beat played and passed."""
    lines = [{"product_id": add_product(seller, name, 120_000)["product_id"]} for name in names]
    order = add_order(seller, order_code, lines)
    started = start(Shop(seller, order_code, order))
    play_all(started)
    return started


def assess(started: Started) -> None:
    """Run the pipeline of a request that has played to the end."""
    event = {"shop_id": started.shop.shop_id, "request_id": started.request_id}
    assert pipeline.handler(event, None)["result"] == "ready"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert all(isinstance(row, dict) for row in rows)
    return rows


def read_timing(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))
