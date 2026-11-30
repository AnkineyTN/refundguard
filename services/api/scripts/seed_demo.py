"""Load demo data and trial accounts (task C5; docs/plan.md C5, api.md "Don dung thu (C5)").

Run it from `services/api` so that `app` can be imported:

    uv run python -m scripts.seed_demo --accounts 5 --requests ../../infra/seed/requests.example.jsonl

It builds on the code of `app/` (`accounts.create_seller`, `products.create_product`, `orders.create_order`), so a
sample row is the same row the endpoints write. Where `app/` has no function yet, this script writes the row itself
and says so below (reference images, the `is_sample` flag, and sample requests: C2c is not merged).

Configuration comes from the environment, like `ApiFunction` (`STAGE`, `TABLE_PREFIX`, `MEDIA_BUCKET`,
`SESSION_KEY_PARAM`, `PUBLIC_BASE_URL`, `AWS_REGION`), plus:

- `TRIAL_PHONES`: comma-separated Vietnamese phone numbers (10 digits, starting with 0), one per trial account.
- `TRIAL_ACCOUNT_PASSWORD`: the password every trial account gets (8 to 72 characters).

Running it again adds nothing: an existing account keeps its shop, a sample product with the same name is skipped, a
shop that already has 20 sample orders gets no more, and a sample request with the same (account, order code) is not
loaded twice. The password, the signing key and cookies are never printed.

Manifest of sample requests (`--requests`, JSON Lines, one request per line):

    {"account": 1, "order_code": "MAU-01", "items": [
        {"product": 1, "quantity": 2, "complaint_text": "...", "classification": {<ClassificationItem without item_id>},
         "verdict": {<Verdict>}, "frames": {"overview": "frames/a.jpg", "closeup": "frames/b.jpg"}}]}

`account` is the trial account number (1 to N). `product` is 1 to 3, the sample product of the line, and `quantity`
(1 to 99, default 1) is how many units the line holds. The order `order_code` is created for the request, one line per
entry of `items` (`i1`, `i2`, ...); two entries of one request cannot name the same product, as in an order. A `verdict` is required for
groups `physical_damage` and `wrong_item` and not allowed for `not_verifiable`. Frame paths are relative to the manifest
and must be JPEG files of at most 1.5 MB; they are uploaded under `samples/{shop_id}/{request_id}/`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError
from pydantic import ValidationError

from app import accounts, clock, crypto, db, ids, orders, products
from app.config import get_settings
from app.errors import HttpError
from app.schemas.generated import (
    ApiErrorCode,
    ClassificationItem,
    ComplaintGroup,
    EvidenceImage,
    ImageSlot,
    ProductCreateRequest,
    Verdict,
)
from app.signing_key import get_signing_key

SAMPLE_PRODUCTS: tuple[tuple[str, int], ...] = (
    ("Cốc gốm men lam", 250_000),
    ("Bình hoa gốm men rạn", 480_000),
    ("Đĩa gốm men lam", 320_000),
)
SAMPLE_ORDERS_PER_SHOP = 20
MAX_QUANTITY = 99  # data.md `orders.items[].quantity`
MAX_FRAME_BYTES = 1_500_000  # data.md section 3: a frame is at most 1.5 MB
FRAME_SLOTS = (ImageSlot.overview, ImageSlot.closeup, ImageSlot.rotate)
JPEG_MAGIC = b"\xff\xd8"
DEFAULT_REFERENCES = Path(__file__).resolve().parents[3] / "infra" / "seed" / "references"
PHONE = re.compile(r"0[0-9]{9}")
SAMPLE_BUYER_NAME = "Người mua mẫu"
SAMPLE_BUYER_EMAIL = "nguoi-mua-mau@example.com"
# From the worst label to the best (api.md section 5, inbox): the label of a request is the worst of its items.
LABEL_ORDER = ("suspected_fake", "need_more_evidence", "not_photo_verified", "trusted")
NOT_PHOTO_VERIFIED = "not_photo_verified"
# Same value as PROMPT_VERSION in services/ai/app/classify/prompt.py. services/api does not import services/ai, so it is
# written here; tests/seed/test_seed_demo.py reads that file and fails when the two differ.
CLASSIFY_PROMPT_VERSION = "classify-v2"


class SeedError(Exception):
    """The input is wrong or incomplete. The message never holds a password, a key or a phone number."""


# ------------------------------------------------------------------------------------------------ input


@dataclass(frozen=True, slots=True)
class ManifestItem:
    product: int
    quantity: int
    complaint_text: str
    classification: ClassificationItem
    verdict: Verdict | None
    frames: dict[ImageSlot, Path]


@dataclass(frozen=True, slots=True)
class ManifestRequest:
    account: int
    order_code: str
    items: list[ManifestItem]


@dataclass(slots=True)
class Counts:
    """Records created for one account."""

    accounts: int = 0
    products: int = 0
    orders: int = 0
    requests: int = 0
    objects: int = 0  # files put on S3


@dataclass(frozen=True, slots=True)
class Plan:
    phones: list[str]
    password: str = field(repr=False)
    references: list[Path]
    requests: list[ManifestRequest]


def parse_phones(raw: str, count: int) -> list[str]:
    phones = [part.strip() for part in raw.split(",") if part.strip()]
    if len(phones) < count:
        raise SeedError(f"TRIAL_PHONES has {len(phones)} numbers but --accounts is {count}")
    phones = phones[:count]
    for position, phone in enumerate(phones, start=1):
        if not PHONE.fullmatch(phone):
            raise SeedError(f"TRIAL_PHONES entry {position} is not a 10-digit number starting with 0")
    if len(set(phones)) != len(phones):
        raise SeedError("TRIAL_PHONES lists the same number twice")
    return phones


def mask_phone(phone: str) -> str:
    """`0901000101` becomes `0******101`: AGENTS.md rule 9 keeps full numbers out of logs. Not a secret, but personal."""
    return f"{phone[0]}{'*' * (len(phone) - 4)}{phone[-3:]}"


def check_password(password: str) -> str:
    if not 8 <= len(password) <= 72:
        raise SeedError("TRIAL_ACCOUNT_PASSWORD must be 8 to 72 characters")
    return password


def find_references(folder: Path) -> list[Path]:
    """The 3 reference images (JPEG files, in name order). Raises before anything is written when they are missing."""
    found = (
        sorted(path for path in folder.glob("*") if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg"})
        if folder.is_dir()
        else []
    )
    if len(found) < len(SAMPLE_PRODUCTS):
        raise SeedError(
            f"{folder} needs {len(SAMPLE_PRODUCTS)} JPEG reference images (.jpg) and has {len(found)}; "
            "see infra/seed/references/README.md"
        )
    chosen = found[: len(SAMPLE_PRODUCTS)]
    for path in chosen:
        if not path.read_bytes().startswith(JPEG_MAGIC):
            raise SeedError(f"{path.name} is not a JPEG file")
    return chosen


def _frame(base: Path, relative: object, where: str) -> Path:
    if not isinstance(relative, str) or not relative:
        raise SeedError(f"{where}: a frame path must be a text")
    path = (base / relative).resolve()
    if not path.is_file():
        raise SeedError(f"{where}: frame file {relative!r} does not exist")
    data = path.read_bytes()
    if not data.startswith(JPEG_MAGIC) or len(data) > MAX_FRAME_BYTES:
        raise SeedError(f"{where}: frame {relative!r} must be a JPEG of at most 1.5 MB")
    return path


def _item(raw: Any, number: int, base: Path, where: str) -> ManifestItem:
    here = f"{where} item {number}"
    if not isinstance(raw, dict):
        raise SeedError(f"{here}: must be an object")
    unknown = set(raw) - {"product", "quantity", "complaint_text", "classification", "verdict", "frames"}
    if unknown:
        raise SeedError(f"{here}: unknown field {min(unknown)!r}")
    product = raw.get("product")
    if not isinstance(product, int) or isinstance(product, bool) or not 1 <= product <= len(SAMPLE_PRODUCTS):
        raise SeedError(f"{here}: product must be 1 to {len(SAMPLE_PRODUCTS)}")
    quantity = raw.get("quantity", 1)
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= MAX_QUANTITY:
        raise SeedError(f"{here}: quantity must be 1 to {MAX_QUANTITY}")
    text = raw.get("complaint_text")
    if not isinstance(text, str) or not 5 <= len(text) <= 1000:
        raise SeedError(f"{here}: complaint_text must be 5 to 1000 characters")
    classification_raw = raw.get("classification")
    if not isinstance(classification_raw, dict):
        raise SeedError(f"{here}: classification is required")
    try:
        classification = ClassificationItem.model_validate({**classification_raw, "item_id": f"i{number}"})
        verdict = Verdict.model_validate(raw["verdict"]) if raw.get("verdict") is not None else None
    except ValidationError as error:
        loc = ".".join(str(part) for part in error.errors()[0]["loc"])
        raise SeedError(f"{here}: invalid classification or verdict at {loc!r}") from None
    needs_verdict = classification.group is not ComplaintGroup.not_verifiable
    if needs_verdict and verdict is None:
        raise SeedError(f"{here}: a {classification.group.value} item needs a verdict")
    if not needs_verdict and verdict is not None:
        raise SeedError(f"{here}: a not_verifiable item has no verdict")
    frames_raw = raw.get("frames") or {}
    if not isinstance(frames_raw, dict) or (frames_raw and not needs_verdict):
        raise SeedError(f"{here}: frames is an object, and only for items with a verdict")
    frames: dict[ImageSlot, Path] = {}
    for slot_name, relative in frames_raw.items():
        try:
            slot = ImageSlot(slot_name)
        except ValueError:
            raise SeedError(f"{here}: unknown frame slot {slot_name!r}") from None
        if slot not in FRAME_SLOTS:
            raise SeedError(f"{here}: frame slot {slot_name!r} must be overview, closeup or rotate")
        frames[slot] = _frame(base, relative, here)
    return ManifestItem(product, quantity, text, classification, verdict, frames)


def load_manifest(path: Path, accounts_count: int) -> list[ManifestRequest]:
    """Read and check the whole manifest before anything is written."""
    if not path.is_file():
        raise SeedError(f"manifest {path} does not exist")
    base = path.resolve().parent
    found: list[ManifestRequest] = []
    seen: set[tuple[int, str]] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        where = f"manifest line {number}"
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            raise SeedError(f"{where}: not valid JSON") from None
        if not isinstance(raw, dict) or set(raw) - {"account", "order_code", "items"}:
            raise SeedError(f"{where}: must be an object with account, order_code and items")
        account = raw.get("account")
        if not isinstance(account, int) or isinstance(account, bool) or not 1 <= account <= accounts_count:
            raise SeedError(f"{where}: account must be 1 to {accounts_count}")
        code = raw.get("order_code")
        if not isinstance(code, str) or code != orders.normalize_code(code) or not ids.is_order_code(code):
            raise SeedError(f"{where}: order_code must be upper case, 3 to 32 characters of A-Z, 0-9, _ and -")
        items_raw = raw.get("items")
        if not isinstance(items_raw, list) or not 1 <= len(items_raw) <= 10:
            raise SeedError(f"{where}: items must hold 1 to 10 entries")
        if (account, code) in seen:
            raise SeedError(f"{where}: the order code is used twice for account {account}")
        seen.add((account, code))
        items = [_item(entry, index, base, where) for index, entry in enumerate(items_raw, start=1)]
        used = [item.product for item in items]
        if len(set(used)) != len(used):
            raise SeedError(f"{where}: two items name the same product; an order has one line per product")
        found.append(ManifestRequest(account, code, items))
    return found


# ------------------------------------------------------------------------------------------------ writing


def _s3() -> Any:
    return boto3.client("s3", region_name=get_settings().aws_region)


def _put_jpeg(key: str, body: bytes) -> None:
    _s3().put_object(Bucket=get_settings().media_bucket, Key=key, Body=body, ContentType="image/jpeg")


def _ensure_account(phone: str, k: int, password: str, counts: Counts) -> str:
    """The shop id of trial account `k`: the existing one, or a new account and shop."""
    existing = accounts.find_account(phone)
    if existing is not None:
        if accounts.find_shop(existing.shop_id) is None:
            raise SeedError(f"trial account {k} has no shop")
        shop_id = existing.shop_id
    else:
        shop_id = accounts.create_seller(
            phone=phone,
            full_name=f"Người dùng thử {k}",
            email=f"trial-{k}@example.com",
            shop_name=f"Shop dùng thử {k}",
            password_hash=crypto.hash_password(password),
        )
        counts.accounts += 1
    # data.md `shops.is_demo`: create_seller writes false. Set on every run, so a run that died after create_seller is
    # repaired by the next one.
    db.table("shops").update_item(
        Key={"shop_id": shop_id},
        UpdateExpression="SET is_demo = :yes",
        ConditionExpression="attribute_exists(shop_id)",
        ExpressionAttributeValues={":yes": True},
    )
    return shop_id


def _flag_sample(shop_id: str, product_id: str) -> None:
    db.table("products").update_item(
        Key={"shop_id": shop_id, "product_id": product_id},
        UpdateExpression="SET is_sample = :yes",
        ConditionExpression="attribute_exists(product_id)",
        ExpressionAttributeValues={":yes": True},
    )


def _ensure_products(shop_id: str, references: Sequence[Path], counts: Counts) -> list[dict[str, Any]]:
    """The 3 sample products of the shop in `SAMPLE_PRODUCTS` order. A product with the same name is kept."""
    # Every product of the shop, not only the ones flagged: a run that died between create_product and the flag update
    # leaves a product with the right name and `is_sample: false`. It is reused and flagged again, not duplicated.
    have = {row["name"]: row for row in db.query_by_shop("products", shop_id)}
    rows: list[dict[str, Any]] = []
    for (name, price), image in zip(SAMPLE_PRODUCTS, references, strict=True):
        if name in have:
            row = have[name]
            if row.get("is_sample") is not True:
                _flag_sample(shop_id, row["product_id"])
                row = {**row, "is_sample": True}
            rows.append(row)
            continue
        image_id = ids.new_ulid(int(clock.now().timestamp() * 1000))
        _put_jpeg(f"references/{shop_id}/{image_id}.jpg", image.read_bytes())
        counts.objects += 1
        created = products.create_product(
            shop_id, ProductCreateRequest(name=name, price_vnd=price, image_ids=[image_id])
        )
        # create_product writes `is_sample: false` and app/ has no way to ask for true; the endpoint 7 row is the same.
        _flag_sample(shop_id, created.product_id)
        fresh = db.get_item("products", {"shop_id": shop_id, "product_id": created.product_id})
        assert fresh is not None
        rows.append(fresh)
        counts.products += 1
    return rows


def _order_plan(index: int) -> list[tuple[int, int]]:
    """(product number 0 to 2, quantity) of the lines of sample order `index`: 1 to 3 lines, each a different product.
    Every 4th order (0, 4, 8, ...) has a first line of 2 or 3 units, so 5 of the 20 orders have a quantity above 1."""
    numbers = [(index + step) % len(SAMPLE_PRODUCTS) for step in range(1 + index % 3)]
    first = 2 + (index // 4) % 2 if index % 4 == 0 else 1
    return [(number, first if position == 0 else 1) for position, number in enumerate(numbers)]


def _ensure_sample_orders(
    shop_id: str, product_rows: Sequence[dict[str, Any]], reserved_codes: set[str], counts: Counts
) -> None:
    """Top the shop up to 20 sample orders. Orders of the manifest and trial orders are not sample orders."""
    rows = db.query_by_shop("orders", shop_id, attributes=["order_code", "is_trial"])
    have = sum(1 for row in rows if not row.get("is_trial") and row["order_code"] not in reserved_codes)
    for index in range(have, SAMPLE_ORDERS_PER_SHOP):
        lines = [
            orders.Line(product_rows[number]["product_id"], quantity=quantity)
            for number, quantity in _order_plan(index)
        ]
        for _ in range(5):
            try:
                orders.create_order(shop_id, orders.suggest_code(shop_id).order_code, lines)
                break
            except HttpError as error:
                if error.code is not ApiErrorCode.order_code_taken:
                    raise
        else:
            raise SeedError("no free order code found")
        counts.orders += 1


def _worst_label(labels: Sequence[str]) -> str:
    return min(labels, key=LABEL_ORDER.index)


def _request_exists(shop_id: str, order_code: str) -> bool:
    found = db.query_by_shop(
        "requests",
        shop_id,
        attributes=["request_id"],
        only=Attr("order_code").eq(order_code) & Attr("is_sample").eq(True),
    )
    return bool(found)


def _ensure_manifest_order(
    shop_id: str, request: ManifestRequest, product_rows: Sequence[dict[str, Any]], counts: Counts
) -> dict[str, Any]:
    lines = [
        orders.Line(product_rows[item.product - 1]["product_id"], quantity=item.quantity) for item in request.items
    ]
    try:
        orders.create_order(shop_id, request.order_code, lines)
        counts.orders += 1
    except HttpError as error:
        if error.code is not ApiErrorCode.order_code_taken:
            raise
    row = orders.find_order(shop_id, request.order_code)
    assert row is not None
    stored = [(item["product_id"], item.get("quantity", 1)) for item in row["items"]]
    if stored != [(line.product_id, line.quantity) for line in lines]:
        raise SeedError(f"order {request.order_code} of account exists with other lines than the manifest")
    return row


def _load_request(
    shop_id: str,
    request: ManifestRequest,
    product_rows: Sequence[dict[str, Any]],
    ip_hash: str,
    counts: Counts,
) -> bool:
    """Write one sample request with its order lock in one transaction. False when it was already there."""
    if _request_exists(shop_id, request.order_code):
        return False
    order = _ensure_manifest_order(shop_id, request, product_rows, counts)
    moment = clock.now()
    request_id = ids.new_ulid(int(moment.timestamp() * 1000))
    created_at = clock.iso_utc(moment)
    entries: list[dict[str, Any]] = []
    for line, item in zip(order["items"], request.items, strict=True):
        item_id: str = line["item_id"]
        entry: dict[str, Any] = {
            "item_id": item_id,
            "product_id": line["product_id"],
            "product_name": line["product_name"],
            "price_vnd": line["price_vnd"],
            "quantity": line["quantity"],
            "line_value_vnd": line["line_value_vnd"],
            "complaint_text": item.complaint_text,
            "classification": item.classification.model_dump(mode="json"),
        }
        if item.verdict is None:
            entry.update(label=NOT_PHOTO_VERIFIED, trust_score=None)
        else:
            evidence: list[EvidenceImage] = []
            for slot, path in item.frames.items():
                key = f"samples/{shop_id}/{request_id}/{item_id}-{slot.value}.jpg"
                _put_jpeg(key, path.read_bytes())
                counts.objects += 1
                evidence.append(EvidenceImage(slot=slot, s3_key=key))
            product = product_rows[item.product - 1]
            for number, key in enumerate(product["image_keys"][:3], start=1):
                evidence.append(EvidenceImage(slot=ImageSlot(f"reference_{number}"), s3_key=key))
            verdict = item.verdict.model_copy(
                update={"request_id": request_id, "item_id": item_id, "evidence_images": evidence}
            )
            entry.update(
                verdict=verdict.model_dump(mode="json"),
                label=verdict.label.value,
                trust_score=verdict.trust_score,
            )
        entries.append(entry)
    scores = [entry["trust_score"] for entry in entries if entry["trust_score"] is not None]
    tiers = [item.verdict.model_tier.value for item in request.items if item.verdict is not None]
    has_verdict = bool(tiers)
    row: dict[str, Any] = {
        "shop_id": shop_id,
        "request_id": request_id,
        "order_code": request.order_code,
        "buyer_name": SAMPLE_BUYER_NAME,
        "buyer_email": SAMPLE_BUYER_EMAIL,
        "client_ip_hash": ip_hash,
        "items": entries,
        "classification_source": "model",
        "prompt_version": CLASSIFY_PROMPT_VERSION,
        "status": "ready",
        "label": _worst_label([entry["label"] for entry in entries]),
        "trust_score": min(scores) if scores else None,
        "assess_tier": "strong" if "strong" in tiers else "fast",
        "cost_estimate_micros": 0,
        "capture": [],
        "frames_deleted": False,
        "is_sample": True,
        "created_at": created_at,
        "updated_at": created_at,
    }
    if has_verdict:
        row["assessed_at"] = created_at
    names = {f"#i{number}": entry["item_id"] for number, entry in enumerate(entries)}
    lock = {
        "Update": {
            "TableName": db.table_name("orders"),
            "Key": {"shop_id": shop_id, "order_code": request.order_code},
            "UpdateExpression": "SET has_requests = :yes, "
            + ", ".join(f"active_requests.{name} = :rid" for name in names),
            "ConditionExpression": "attribute_exists(order_code) AND "
            + " AND ".join(f"attribute_not_exists(active_requests.{name})" for name in names),
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": {":rid": request_id, ":yes": True},
        }
    }
    put = {
        "Put": {
            "TableName": db.table_name("requests"),
            "Item": row,
            "ConditionExpression": "attribute_not_exists(request_id)",
        }
    }
    try:
        db.dynamodb_client().transact_write_items(TransactItems=[lock, put])  # type: ignore[list-item]
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
            print(f"warning: order {request.order_code}: a line already has an open request; skipped", file=sys.stderr)
            return False
        raise
    counts.requests += 1
    return True


def seed_account(phone: str, k: int, plan: Plan) -> tuple[str, Counts]:
    counts = Counts()
    shop_id = _ensure_account(phone, k, plan.password, counts)
    product_rows = _ensure_products(shop_id, plan.references, counts)
    mine = [request for request in plan.requests if request.account == k]
    _ensure_sample_orders(shop_id, product_rows, {request.order_code for request in mine}, counts)
    if mine:
        ip_hash = crypto.keyed_hash(get_signing_key(), "sample-request")
        for request in mine:
            _load_request(shop_id, request, product_rows, ip_hash, counts)
    return shop_id, counts


# ------------------------------------------------------------------------------------------------ main


def build_plan(args: argparse.Namespace, env: Mapping[str, str]) -> Plan:
    if args.accounts < 1:
        raise SeedError("--accounts must be at least 1")
    phones = parse_phones(env.get("TRIAL_PHONES", ""), args.accounts)
    password = check_password(env.get("TRIAL_ACCOUNT_PASSWORD", ""))
    references = find_references(Path(args.references))
    requests = load_manifest(Path(args.requests), args.accounts) if args.requests else []
    return Plan(phones, password, references, requests)


def run(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load demo data and trial accounts.")
    parser.add_argument("--accounts", type=int, default=5, help="number of trial accounts (default 5)")
    parser.add_argument("--references", default=str(DEFAULT_REFERENCES), help="folder with the 3 reference JPEGs")
    parser.add_argument("--requests", default="", help="JSON Lines manifest of sample requests (optional)")
    args = parser.parse_args(argv)
    try:
        plan = build_plan(args, os.environ if env is None else env)
        for k, phone in enumerate(plan.phones, start=1):
            shop_id, counts = seed_account(phone, k, plan)
            print(
                f"account {k}: phone={mask_phone(phone)} shop_url={accounts.shop_url(shop_id)} created: "
                f"accounts={counts.accounts} products={counts.products} orders={counts.orders} "
                f"requests={counts.requests} files={counts.objects}"
            )
    except SeedError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
