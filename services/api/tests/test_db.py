"""app.db: logical table names, a boto3 client reused across Lambda invocations, Decimal -> int on read."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import boto3
import pytest

from app import db


def test_table_name_adds_the_prefix_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert db.table_name("orders") == "tk-test-orders"
    monkeypatch.setenv("TABLE_PREFIX", "tk-prod-")
    assert db.table_name("orders") == "tk-prod-orders"


def test_default_prefix_is_a_local_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TABLE_PREFIX")
    assert db.table_name("shops") == "tk-local-shops"


def test_unknown_logical_name_is_rejected() -> None:
    with pytest.raises(ValueError, match="ordres"):
        db.table_name("ordres")  # type: ignore[arg-type]


@pytest.mark.usefixtures("aws")
def test_table_is_bound_to_the_prefixed_name() -> None:
    assert db.table("orders").name == "tk-test-orders"


@pytest.mark.usefixtures("aws")
def test_the_client_is_reused_between_calls() -> None:
    assert db.dynamodb_client() is db.dynamodb_client()
    assert db.dynamodb_resource() is db.dynamodb_resource()
    assert db.dynamodb_resource().meta.client is db.dynamodb_client()


@pytest.mark.usefixtures("aws")
def test_boto3_is_asked_for_a_client_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[tuple[Any, ...]] = []
    real = boto3.resource

    def counting(*args: Any, **kwargs: Any) -> Any:
        built.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(boto3, "resource", counting)
    for _ in range(5):
        db.table("shops")
        db.dynamodb_client()
    assert len(built) == 1


@pytest.mark.usefixtures("aws")
def test_reset_cache_builds_a_new_client() -> None:
    first = db.dynamodb_client()
    db.reset_cache()
    assert db.dynamodb_client() is not first


@pytest.mark.usefixtures("aws")
def test_client_uses_the_configured_region(monkeypatch: pytest.MonkeyPatch) -> None:
    assert db.dynamodb_client().meta.region_name == "ap-southeast-2"
    monkeypatch.setenv("AWS_REGION", "us-east-2")
    assert db.dynamodb_client().meta.region_name == "us-east-2"


# ------------------------------------------------------------------------------------ Decimal -> int


def test_decimals_become_ints_at_any_depth() -> None:
    value = {
        "count": Decimal(5),
        "items": [Decimal(1), {"n": Decimal(-3)}],
        "nested": {"deep": {"cost_usd_micros": Decimal(12345)}},
        "text": "7",
        "flag": True,
        "nothing": None,
    }
    result = db.decimals_to_int(value)
    assert result == {
        "count": 5,
        "items": [1, {"n": -3}],
        "nested": {"deep": {"cost_usd_micros": 12345}},
        "text": "7",
        "flag": True,
        "nothing": None,
    }
    assert type(result["count"]) is int
    assert type(result["items"][1]["n"]) is int
    assert result["flag"] is True  # a bool is not turned into 1


def test_decimals_in_a_set_become_ints() -> None:
    assert db.decimals_to_int({Decimal(1), Decimal(2)}) == {1, 2}


def test_exponent_form_and_large_numbers_are_exact() -> None:
    assert db.decimals_to_int(Decimal("1E+2")) == 100
    assert db.decimals_to_int(Decimal(12345678901234567890)) == 12345678901234567890
    assert db.decimals_to_int(Decimal("5.0")) == 5


def test_a_fractional_number_is_a_data_error() -> None:
    with pytest.raises(ValueError, match="integer"):
        db.decimals_to_int({"cost": Decimal("1.5")})


def test_the_input_is_not_modified() -> None:
    original = {"a": [Decimal(1)]}
    db.decimals_to_int(original)
    assert original == {"a": [Decimal(1)]}
    assert isinstance(original["a"][0], Decimal)


# ----------------------------------------------------------------------------------------- get_item


@pytest.mark.usefixtures("tables")
def test_get_item_returns_ints_not_decimals() -> None:
    db.table("orders").put_item(
        Item={"shop_id": "k7m4q2xa", "order_code": "DH-1", "order_value_vnd": 1_500_000, "is_trial": False}
    )
    raw = db.table("orders").get_item(Key={"shop_id": "k7m4q2xa", "order_code": "DH-1"})["Item"]
    assert isinstance(raw["order_value_vnd"], Decimal)  # what boto3 does on its own

    item = db.get_item("orders", {"shop_id": "k7m4q2xa", "order_code": "DH-1"})
    assert item == {"shop_id": "k7m4q2xa", "order_code": "DH-1", "order_value_vnd": 1_500_000, "is_trial": False}
    assert item is not None and type(item["order_value_vnd"]) is int


@pytest.mark.usefixtures("tables")
def test_get_item_for_a_missing_key_is_none() -> None:
    assert db.get_item("orders", {"shop_id": "k7m4q2xa", "order_code": "NOPE"}) is None


@pytest.mark.usefixtures("tables")
def test_get_item_can_read_only_some_attributes() -> None:
    db.table("shops").put_item(Item={"shop_id": "k7m4q2xa", "shop_name": "Gốm", "owner_phone": "0912345678"})
    item = db.get_item("shops", {"shop_id": "k7m4q2xa"}, attributes=["shop_id", "shop_name"])
    assert item == {"shop_id": "k7m4q2xa", "shop_name": "Gốm"}


@pytest.mark.usefixtures("tables")
def test_get_item_projection_handles_reserved_words() -> None:
    """`name` and `status` are DynamoDB reserved words, and products and requests have them."""
    db.table("products").put_item(Item={"shop_id": "s", "product_id": "p", "name": "Bình hoa", "image_ids": ["i"]})
    item = db.get_item("products", {"shop_id": "s", "product_id": "p"}, attributes=["name"])
    assert item == {"name": "Bình hoa"}


@pytest.mark.usefixtures("tables")
def test_numbers_written_through_the_client_come_back_as_ints() -> None:
    db.dynamodb_client().update_item(
        TableName=db.table_name("counters"),
        Key={"counter_key": "cost#2026-11-29"},
        UpdateExpression="ADD cost_usd_micros :c",
        ExpressionAttributeValues={":c": 250_000},
    )
    item = db.get_item("counters", {"counter_key": "cost#2026-11-29"})
    assert item == {"counter_key": "cost#2026-11-29", "cost_usd_micros": 250_000}
    assert item is not None and type(item["cost_usd_micros"]) is int


@pytest.mark.usefixtures("tables")
def test_client_takes_plain_python_values_in_a_transaction() -> None:
    """C2a/C2c need TransactWriteItems; the shared client accepts native values, so callers need no serializer."""
    client = db.dynamodb_client()
    client.transact_write_items(
        TransactItems=[
            {
                "Put": {
                    "TableName": db.table_name("orders"),
                    "Item": {"shop_id": "s", "order_code": "DH-9", "order_value_vnd": 3},
                    "ConditionExpression": "attribute_not_exists(order_code)",
                }
            },
            {"Put": {"TableName": db.table_name("counters"), "Item": {"counter_key": "x", "count": 1}}},
        ]
    )
    assert db.get_item("orders", {"shop_id": "s", "order_code": "DH-9"}) == {
        "shop_id": "s",
        "order_code": "DH-9",
        "order_value_vnd": 3,
    }
