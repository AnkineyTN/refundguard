"""app.tables: the 9 DynamoDB tables of docs/contracts/data.md section 2, and create_tables for moto."""

from __future__ import annotations

import re
from typing import Any

import boto3
import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from app.tables import TABLE_NAMES, TABLES, TableSpec, create_tables
from tests.contract_schema import REPO_ROOT

DATA_MD = REPO_ROOT / "docs" / "contracts" / "data.md"

# What data.md section 2 lists, written out so a broken parser cannot make the doc check pass by accident.
EXPECTED = {
    "shops": ("shop_id", None, None),
    "accounts": ("phone", None, None),
    "products": ("shop_id", "product_id", None),
    "orders": ("shop_id", "order_code", None),
    "requests": ("shop_id", "request_id", None),
    "capture_sessions": ("request_id", None, "ttl"),
    "handoffs": ("token_hash", None, "ttl"),
    "audit_log": ("request_id", "at_event", None),
    "counters": ("counter_key", None, "ttl"),
}


def documented_tables() -> dict[str, tuple[str, str | None, str | None]]:
    """Parse the table `| Bảng | PK | SK | TTL |` under '## 2. Các bảng' of data.md."""
    text = DATA_MD.read_text(encoding="utf-8")
    section = text.split("## 2. Các bảng", 1)[1].split("\n### ", 1)[0]

    def cell(value: str) -> str | None:
        match = re.fullmatch(r"`(\w+)`", value.strip())
        return match.group(1) if match else None  # "—" means none

    rows: dict[str, tuple[str, str | None, str | None]] = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0].startswith("`"):
            name, pk, sk, ttl = cell(cells[0]), cell(cells[1]), cell(cells[2]), cell(cells[3])
            assert name is not None and pk is not None
            rows[name] = (pk, sk, ttl)
    return rows


def spec_tuple(spec: TableSpec) -> tuple[str, str | None, str | None]:
    return (spec.partition_key, spec.sort_key, spec.ttl_attribute)


def test_there_are_nine_tables() -> None:
    assert len(TABLES) == 9
    assert len(set(TABLE_NAMES)) == 9
    assert [spec.name for spec in TABLES] == list(TABLE_NAMES)


def test_keys_and_ttl_match_the_expected_design() -> None:
    assert {spec.name: spec_tuple(spec) for spec in TABLES} == EXPECTED


def test_keys_and_ttl_match_data_md() -> None:
    documented = documented_tables()
    assert len(documented) == 9, "the parser should find the 9 rows of the table in data.md"
    assert documented == EXPECTED
    assert {spec.name: spec_tuple(spec) for spec in TABLES} == documented


def test_attribute_names_are_snake_case() -> None:
    for spec in TABLES:
        for attribute in (spec.partition_key, spec.sort_key, spec.ttl_attribute):
            assert attribute is None or re.fullmatch(r"[a-z][a-z0-9_]*", attribute)


def test_a_spec_is_immutable() -> None:
    spec: Any = TABLES[0]
    with pytest.raises(AttributeError):
        spec.name = "orders"


@pytest.mark.usefixtures("aws")
def test_create_tables_creates_all_nine_in_moto() -> None:
    client: DynamoDBClient = boto3.client("dynamodb", region_name="ap-southeast-1")
    created = create_tables(client, "tk-demo-")
    assert sorted(created) == sorted(f"tk-demo-{name}" for name in EXPECTED)
    assert sorted(client.list_tables()["TableNames"]) == sorted(created)


@pytest.mark.usefixtures("aws")
def test_created_tables_have_the_documented_keys_ttl_and_billing() -> None:
    client: DynamoDBClient = boto3.client("dynamodb", region_name="ap-southeast-1")
    create_tables(client, "tk-demo-")
    for name, (pk, sk, ttl) in EXPECTED.items():
        table = client.describe_table(TableName=f"tk-demo-{name}")["Table"]
        expected_keys = [{"AttributeName": pk, "KeyType": "HASH"}]
        if sk:
            expected_keys.append({"AttributeName": sk, "KeyType": "RANGE"})
        assert table["KeySchema"] == expected_keys, name
        assert {a["AttributeName"]: a["AttributeType"] for a in table["AttributeDefinitions"]} == {
            key["AttributeName"]: "S" for key in expected_keys
        }  # every key is a string
        assert table["BillingModeSummary"]["BillingMode"] == "PAY_PER_REQUEST", name
        assert not table.get("GlobalSecondaryIndexes") and not table.get("LocalSecondaryIndexes"), name  # no GSI or LSI
        time_to_live = client.describe_time_to_live(TableName=f"tk-demo-{name}")["TimeToLiveDescription"]
        if ttl:
            assert time_to_live["TimeToLiveStatus"] == "ENABLED", name
            assert time_to_live["AttributeName"] == ttl, name
        else:
            assert time_to_live["TimeToLiveStatus"] == "DISABLED", name


@pytest.mark.usefixtures("aws")
def test_create_tables_uses_the_prefix_it_is_given() -> None:
    client: DynamoDBClient = boto3.client("dynamodb", region_name="ap-southeast-1")
    create_tables(client, "tk-a-")
    create_tables(client, "tk-b-")
    assert len(client.list_tables()["TableNames"]) == 18


def test_tables_fixture_creates_the_tables_under_the_test_prefix(tables: list[str]) -> None:
    assert sorted(tables) == sorted(f"tk-test-{name}" for name in EXPECTED)
