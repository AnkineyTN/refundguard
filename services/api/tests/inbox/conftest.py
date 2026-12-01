"""Fixtures and builders for the inbox tests (C3a): `requests`, `capture_sessions` and `audit_log` rows as data.md
describes them, written straight into moto (C2c, which creates them for real, is not needed).

`pytestmark = usefixtures(...)` in each test module brings in `tables`, `session_key` and `media_bucket`.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import pytest

from app import clock, db
from app.inbox import request_label_and_score
from tests import contract_schema
from tests.catalog_helpers import add_order, add_product, lock_line, new_request_id
from tests.events import json_body
from tests.seller_helpers import OTHER_PASSWORD, OTHER_PHONE, Seller, call, make_seller

BUYER_NAME = "Phạm Thị Lan"
BUYER_EMAIL = "lan.pham@example.com"
COMPLAINT = "Bình bị mẻ một miếng ở miệng bình."

_VERDICT_EXAMPLE: dict[str, Any] = json.loads(
    (contract_schema.EXAMPLES / "valid" / "verdict.trusted.json").read_text(encoding="utf-8")
)

# A valid `Challenge` of the contract examples: the secret of a capture session (data.md `capture_sessions`).
_CHALLENGE_EXAMPLE: dict[str, Any] = json.loads(
    (contract_schema.EXAMPLES / "valid" / "classify_result.physical-damage.json").read_text(encoding="utf-8")
)["challenge"]
_CAPTURE_WINDOW = timedelta(minutes=30)
_ONE_DAY = timedelta(days=1)


@pytest.fixture
def seller() -> Seller:
    return make_seller()


@pytest.fixture
def other_seller() -> Seller:
    return make_seller(phone=OTHER_PHONE, password=OTHER_PASSWORD, shop_name="Shop B")


# ------------------------------------------------------------------------------------------- builders


@dataclass
class Line:
    """One item of a request, as `requests.items[]` stores it (data.md)."""

    group: str = "physical_damage"
    label: str | None = None
    score: int | None = None
    verdict: bool = False
    decision: str | None = None
    mismatch: bool = False
    quantity: int = 1
    legacy: bool = False  # a row from before quantities: no `quantity` and no `line_value_vnd`


@dataclass
class Built:
    shop_id: str
    request_id: str
    order_code: str
    item_ids: list[str] = field(default_factory=list)


def verdict_for(shop_id: str, request_id: str, item_id: str, *, label: str, score: int) -> dict[str, Any]:
    """The contract example verdict, moved onto this request and item. Its evidence images are one frame of this
    request and one reference image of this shop."""
    verdict = copy.deepcopy(_VERDICT_EXAMPLE)
    verdict["request_id"] = request_id
    verdict["item_id"] = item_id
    verdict["label"] = label
    verdict["trust_score"] = score
    verdict["evidence_images"] = [
        {"slot": "overview", "s3_key": f"frames/{shop_id}/{request_id}/b1-a1-f1.jpg"},
        {"slot": "closeup", "s3_key": f"frames/{shop_id}/{request_id}/b2-a1-f0.jpg"},
        {"slot": "reference_1", "s3_key": f"references/{shop_id}/01KB2X8M1C3D5F7H9J2K4M6N8P.jpg"},
    ]
    return verdict


def build_request(
    seller: Seller,
    *,
    lines: list[Line] | None = None,
    status: str = "ready",
    order_code: str | None = None,
    request_id: str | None = None,
    lock: bool = True,
    frames_deleted: bool = False,
    is_sample: bool = False,
) -> Built:
    """A product, an order of `len(lines)` lines, and a `requests` row for it. With `lock=True` the order's
    `active_requests` holds every line (what C2c does when it creates the request). A request with an item of
    group (a) or (b) also has a capture summary, `capture_expires_at` and a `capture_sessions` row."""
    lines = lines if lines is not None else [Line()]
    shop_id = seller.shop_id
    request_id = request_id or new_request_id()
    code = order_code or f"DH-{request_id[-6:]}"
    # An order never has two lines of one product: every line gets a product of its own.
    products = [add_product(seller, f"Sản phẩm {n + 1}") for n in range(len(lines))]
    order = add_order(
        seller,
        code,
        [
            {"product_id": product["product_id"], "price_vnd": 100_000 * (n + 1), "quantity": line.quantity}
            for n, (product, line) in enumerate(zip(products, lines, strict=True))
        ],
    )
    items: list[dict[str, Any]] = []
    for line, order_item in zip(lines, order["items"], strict=True):
        item_id = order_item["item_id"]
        label = line.label or ("not_photo_verified" if line.group == "not_verifiable" else None)
        item: dict[str, Any] = {
            "item_id": item_id,
            "product_id": order_item["product_id"],
            "product_name": order_item["product_name"],
            "price_vnd": order_item["price_vnd"],
            "complaint_text": COMPLAINT,
            "classification": {
                "item_id": item_id,
                "group": line.group,
                "wrong_item_kind": None,
                "damage_location_vi": None if line.group == "not_verifiable" else "miệng bình",
                "product_mismatch": line.mismatch,
                "product_mismatch_note_vi": "Không khớp sản phẩm." if line.mismatch else None,
            },
            "label": label,
            "trust_score": line.score,
            "decision": None
            if line.decision is None
            else {"decision": line.decision, "note": "Ghi chú cũ.", "decided_at": "2026-11-29T08:50:00.000Z"},
        }
        if line.verdict:
            assert label is not None and label != "not_photo_verified" and line.score is not None
            item["verdict"] = verdict_for(shop_id, request_id, item_id, label=label, score=line.score)
        if not line.legacy:
            item["quantity"] = order_item["quantity"]
            item["line_value_vnd"] = order_item["line_value_vnd"]
        items.append(item)
        if lock:
            lock_line(shop_id, code, item_id, request_id)
    has_capture = any(_group_of(item) != "not_verifiable" for item in items)
    created = clock.now()
    request_label, request_score = request_label_and_score(items)
    row: dict[str, Any] = {
        "shop_id": shop_id,
        "request_id": request_id,
        "order_code": code,
        "buyer_name": BUYER_NAME,
        "buyer_email": BUYER_EMAIL,
        "client_ip_hash": "0" * 32,
        "items": items,
        "classification_source": "model",
        "prompt_version": "classify-v3",
        "status": status,
        "label": request_label,
        "trust_score": request_score,
        "assess_tier": "strong",
        "cost_estimate_micros": 30_000,
        "capture": capture_summary(shop_id, request_id, [i["item_id"] for i in items]) if has_capture else [],
        "frames_deleted": frames_deleted,
        "is_sample": is_sample,
        "created_at": clock.iso_utc(created),
        "updated_at": clock.iso_utc(created),
    }
    if status in ("ready", "needs_human"):
        row["assessed_at"] = clock.iso_utc(created)
    if has_capture:
        expires = created + _CAPTURE_WINDOW
        row["capture_expires_at"] = clock.iso_utc(expires)
        db.table("capture_sessions").put_item(Item=capture_session_row(shop_id, request_id, expires))
    db.table("requests").put_item(Item=row)
    return Built(shop_id, request_id, code, [i["item_id"] for i in items])


def _group_of(item: dict[str, Any]) -> str:
    return str(item["classification"]["group"])


def capture_session_row(shop_id: str, request_id: str, expires_at: Any) -> dict[str, Any]:
    """A complete `capture_sessions` row as data.md lists it: the secret challenge, the state of each beat, the
    current beat, the device nonce, `expires_at` and `ttl` (one day after `expires_at`)."""
    challenge = copy.deepcopy(_CHALLENGE_EXAMPLE)
    beats = [
        {
            "index": beat["index"],
            "status": "passed",
            "attempt": 1,
            "issued_at": "2026-11-29T08:41:10.000Z",
            "deadline_at": "2026-11-29T08:41:30.000Z",
            "attempts": [{"attempt": 1, "outcome": "pass", "completed_at": "2026-11-29T08:41:26.300Z"}],
        }
        for beat in challenge["beats"]
    ]
    return {
        "request_id": request_id,
        "shop_id": shop_id,
        "challenge": challenge,
        "beats": beats,
        "current_index": len(beats),
        "device_nonce": "dev-" + "a" * 28,
        "status": "complete",
        "rev": 3,
        "expires_at": clock.iso_utc(expires_at),
        "ttl": int((expires_at + _ONE_DAY).timestamp()),
    }


def capture_summary(shop_id: str, request_id: str, item_ids: list[str]) -> list[dict[str, Any]]:
    """Two passed beats in the stored form of `CaptureBeatView`: frames hold an S3 key where the view holds a URL."""
    prefix = f"frames/{shop_id}/{request_id}"
    return [
        {
            "index": 1,
            "role": "overview",
            "template_id": "overview_fingers",
            "item_ids": item_ids[:4],
            "status": "passed",
            "attempts": [
                {
                    "attempt": 1,
                    "instruction_vi": "Đặt sản phẩm trong khung, giơ 2 ngón tay ở bên phải.",
                    "outcome": "pass",
                    "hint_vi": None,
                    "frames": [{"frame_index": n, "s3_key": f"{prefix}/b1-a1-f{n}.jpg"} for n in range(3)],
                    "issued_at": "2026-11-29T08:41:10.000Z",
                    "completed_at": "2026-11-29T08:41:26.300Z",
                }
            ],
        },
        {
            "index": 2,
            "role": "closeup",
            "template_id": "closeup_point",
            "item_ids": item_ids[:1],
            "status": "passed",
            "attempts": [
                {
                    "attempt": 1,
                    "instruction_vi": "Đưa máy lại gần sản phẩm, chỉ vào chỗ hỏng.",
                    "outcome": "pass",
                    "hint_vi": None,
                    "frames": [{"frame_index": 0, "s3_key": f"{prefix}/b2-a1-f0.jpg"}],
                    "issued_at": "2026-11-29T08:41:45.000Z",
                    "completed_at": "2026-11-29T08:42:01.800Z",
                }
            ],
        },
    ]


def put_audit(request_id: str, shop_id: str, at: str, action: str, *, actor: str = "system", detail: str = "x") -> None:
    db.table("audit_log").put_item(
        Item={
            "request_id": request_id,
            "at_event": f"{at}#01KB2Y3J6Q8W4N5T7V9XAC0D{action[:2].upper()}",
            "shop_id": shop_id,
            "at": at,
            "actor": actor,
            "action": action,
            "detail_vi": detail,
        }
    )


def request_row(shop_id: str, request_id: str) -> dict[str, Any]:
    row = db.get_item("requests", {"shop_id": shop_id, "request_id": request_id})
    assert row is not None
    return row


def order_row(shop_id: str, order_code: str) -> dict[str, Any]:
    row = db.get_item("orders", {"shop_id": shop_id, "order_code": order_code})
    assert row is not None
    return row


def get_detail(seller: Seller, request_id: str) -> dict[str, Any]:
    response = call("GET", f"/api/seller/requests/{request_id}", cookie=seller.cookie)
    assert response["statusCode"] == 200, response["body"]
    detail: dict[str, Any] = json_body(response)
    return detail
