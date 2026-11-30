"""Helpers of the seed tests: run the script, read what it wrote, log in as a trial seller."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import boto3

from app import accounts, db
from app.config import get_settings
from app.tables import TABLE_NAMES
from scripts import seed_demo
from tests.events import json_body
from tests.seller_helpers import call, cookie_value, login

PHONES = ("0901000001", "0901000002", "0901000003", "0901000004", "0901000005")
PASSWORD = "mat-khau-dung-thu"
REPO_ROOT = Path(__file__).resolve().parents[4]
EXAMPLE_MANIFEST = REPO_ROOT / "infra" / "seed" / "requests.example.jsonl"


def run_seed(*args: str) -> int:
    """The script's own entry point, with the environment of the test."""
    return seed_demo.run(list(args), dict(os.environ))


def shop_of(k: int) -> str:
    account = accounts.find_account(PHONES[k - 1])
    assert account is not None
    return account.shop_id


def cookie_of(k: int) -> str:
    response = login(PHONES[k - 1], PASSWORD)
    assert response["statusCode"] == 200, response["body"]
    return cookie_value(response)


def get_json(path: str, cookie: str) -> Any:
    response = call("GET", path, cookie=cookie)
    assert response["statusCode"] == 200, response["body"]
    return json_body(response)


def table_sizes() -> dict[str, int]:
    """The number of rows of each table."""
    return {name: len(_scan(name)) for name in TABLE_NAMES}


def _scan(name: str) -> list[dict[str, Any]]:
    table = db.dynamodb_resource().Table(f"{get_settings().table_prefix}{name}")
    rows: list[dict[str, Any]] = []
    start: dict[str, Any] = {}
    while True:
        page = table.scan(**start)
        rows.extend(dict(item) for item in page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return rows
        start = {"ExclusiveStartKey": page["LastEvaluatedKey"]}


def scan(name: str) -> list[dict[str, Any]]:
    return _scan(name)


def object_keys(prefix: str = "") -> list[str]:
    s3 = boto3.client("s3", region_name=get_settings().aws_region)
    found = s3.list_objects_v2(Bucket=get_settings().media_bucket, Prefix=prefix)
    return [str(entry["Key"]) for entry in found.get("Contents", [])]
