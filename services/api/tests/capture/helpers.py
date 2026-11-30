"""Helpers for the C2c tests: a shop with an order, the buyer's calls through the Lambda handler, frames on S3."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import boto3
import pytest

from app import db
from app.config import get_settings
from app.main import handler
from tests.catalog_helpers import add_order, add_product
from tests.events import api_event, json_body
from tests.seller_helpers import Seller, make_seller

VIEWER = "203.0.113.9:4711"
# `app/inbox.py` is C3c's: until it fills `quantity` and `line_value_vnd` in `RequestItemView`, every read of a request
# through the seller inbox fails. Remove the marker where C3c lands (strict=True makes the marker itself fail then).
AWAITS_C3C = pytest.mark.xfail(
    reason="C3c: inbox.py does not yet fill quantity and line_value_vnd of RequestItemView", strict=True
)
BUYER_COOKIE = "tk_buyer"
NAMES = ("Cốc gốm men lam", "Bát sứ trắng", "Đĩa gốm", "Bình hoa")
CODE = "DH-7K2Q9M"
COMPLAINT = "Sản phẩm bị mẻ miệng khi nhận hàng."
CAPTURE_META: dict[str, Any] = {
    "beat_shown_at_client": "2026-11-29T08:00:01.000Z",
    "frame_captured_at_client": ["2026-11-29T08:00:05.000Z", "2026-11-29T08:00:06.000Z", "2026-11-29T08:00:07.000Z"],
    "camera_label": "Integrated Camera",
    "facing_mode": "environment",
    "track_width": 1280,
    "track_height": 720,
    "device_is_mobile": True,
    "hidden_count": 0,
    "camera_restarted": False,
    "user_agent": "pytest",
}


@dataclass(frozen=True)
class Shop:
    seller: Seller
    order_code: str
    order: dict[str, Any]

    @property
    def shop_id(self) -> str:
        return self.seller.shop_id

    @property
    def item_ids(self) -> list[str]:
        return [item["item_id"] for item in self.order["items"]]


def make_shop(
    names: Sequence[str] = NAMES,
    *,
    order_code: str = CODE,
    price: int = 120_000,
    quantities: Sequence[int] | None = None,
) -> Shop:
    """A seller and an order whose lines are `names` in order, one line per product (an order never has two lines
    of one product). `quantities` gives the quantity of each line; it defaults to 1."""
    assert len(set(names)) == len(names), "a product is one line: use `quantities` for several units"
    seller = make_seller()
    lines: list[dict[str, Any]] = []
    for number, name in enumerate(names):
        line: dict[str, Any] = {"product_id": add_product(seller, name, price)["product_id"]}
        if quantities is not None:
            line["quantity"] = quantities[number]
        lines.append(line)
    order = add_order(seller, order_code, lines)
    return Shop(seller, order_code, order)


def many_lines(count: int) -> list[str]:
    """`count` lines: distinct names, so each line is its own product."""
    return [f"Món {number}" for number in range(1, count + 1)]


# ----------------------------------------------------------------------------------------------- calls


def buyer_call(
    method: str,
    path: str,
    *,
    body: Any = None,
    cookie: str | None = None,
    viewer: str = VIEWER,
    headers: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    cookies = [f"{BUYER_COOKIE}={cookie}"] if cookie is not None else []
    return handler(api_event(method, path, body=body, cookies=cookies, viewer_address=viewer, headers=headers), None)


def request_body(item_ids: Sequence[str], *, order_code: str = CODE, complaint: str = COMPLAINT) -> dict[str, Any]:
    return {
        "order_code": order_code,
        "buyer_name": "Trần Văn Minh",
        "buyer_email": "minh.tran@example.com",
        "consent": True,
        "items": [{"item_id": item_id, "complaint_text": complaint} for item_id in item_ids],
    }


def submit(
    shop: Shop, item_ids: Sequence[str] | None = None, *, viewer: str = VIEWER, **changes: Any
) -> dict[str, Any]:
    """Endpoint 20. `item_ids` defaults to every line of the order."""
    body = request_body(shop.item_ids if item_ids is None else item_ids, order_code=shop.order_code)
    body.update(changes)
    return buyer_call("POST", f"/api/buyer/shops/{shop.shop_id}/requests", body=body, viewer=viewer)


def cookie_of(response: Mapping[str, Any]) -> str:
    """The value of `tk_buyer` in the Set-Cookie of a response."""
    cookies = response.get("cookies")
    assert isinstance(cookies, list) and len(cookies) == 1, f"expected one Set-Cookie, got {cookies!r}"
    name, _, rest = cookies[0].partition("=")
    assert name == BUYER_COOKIE
    return str(rest.split(";", 1)[0])


@dataclass(frozen=True)
class Started:
    shop: Shop
    request_id: str
    cookie: str


def start(shop: Shop, item_ids: Sequence[str] | None = None, **changes: Any) -> Started:
    """Send a request that needs a capture, and return the ids and the cookie."""
    response = submit(shop, item_ids, **changes)
    assert response["statusCode"] == 201, response["body"]
    assert json_body(response)["capture_required"] is True
    cookie = cookie_of(response)
    rows = db.query_by_shop("requests", shop.shop_id, newest_first=True, limit=1)
    return Started(shop, rows[0]["request_id"], cookie)


def get_session(started: Started) -> dict[str, Any]:
    return buyer_call("GET", "/api/buyer/session", cookie=started.cookie)


def next_beat(started: Started) -> dict[str, Any]:
    return buyer_call("POST", "/api/buyer/session/beats/next", body={"camera_ready": True}, cookie=started.cookie)


def upload_urls(started: Started, index: int) -> dict[str, Any]:
    return buyer_call("POST", f"/api/buyer/session/beats/{index}/upload-urls", cookie=started.cookie)


def complete(started: Started, index: int, attempt: int) -> dict[str, Any]:
    body = {"attempt": attempt, "capture_meta": CAPTURE_META}
    return buyer_call("POST", f"/api/buyer/session/beats/{index}/complete", body=body, cookie=started.cookie)


def put_frames(
    started: Started,
    index: int,
    attempt: int,
    *,
    frames: Sequence[int] = (0, 1, 2),
    size: int = 20,
    content_type: str = "image/jpeg",
) -> None:
    s3 = boto3.client("s3", region_name=get_settings().aws_region)
    for frame in frames:
        key = f"frames/{started.shop.shop_id}/{started.request_id}/b{index}-a{attempt}-f{frame}.jpg"
        s3.put_object(Bucket=get_settings().media_bucket, Key=key, Body=b"\xff" * size, ContentType=content_type)


def play(started: Started, *, result_ok: bool = True) -> dict[str, Any]:
    """One attempt from start to finish: show the beat, put the frames, say it is done. Returns the (26) response."""
    shown = next_beat(started)
    assert shown["statusCode"] == 200, shown["body"]
    view = json_body(shown)
    put_frames(started, view["index"], view["attempt"])
    return complete(started, view["index"], view["attempt"])


def play_all(started: Started) -> list[dict[str, Any]]:
    """Play every beat to the end (every check passes unless the test queued otherwise)."""
    results: list[dict[str, Any]] = []
    while True:
        response = play(started)
        assert response["statusCode"] == 200, response["body"]
        results.append(json_body(response))
        if results[-1]["next"] == "done":
            return results


def session_row(started: Started) -> dict[str, Any]:
    row = db.get_item("capture_sessions", {"request_id": started.request_id})
    assert row is not None
    return row


def request_row(started: Started) -> dict[str, Any]:
    row = db.get_item("requests", {"shop_id": started.shop.shop_id, "request_id": started.request_id})
    assert row is not None
    return row


def order_row(shop: Shop) -> dict[str, Any]:
    row = db.get_item("orders", {"shop_id": shop.shop_id, "order_code": shop.order_code})
    assert row is not None
    return row
