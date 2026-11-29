"""The 9 DynamoDB tables (docs/contracts/data.md section 2).

This file is the specification in code. Tests create the tables in moto from it (`create_tables`), and C1b checks
the SAM template against it. Every key is a string and every table is on-demand with no secondary index.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, get_args

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import KeySchemaElementTypeDef

# Logical names. The physical name is `{TABLE_PREFIX}{name}`, e.g. `tk-prod-orders`.
TableName = Literal[
    "shops",
    "accounts",
    "products",
    "orders",
    "requests",
    "capture_sessions",
    "handoffs",
    "audit_log",
    "counters",
]
TABLE_NAMES: tuple[TableName, ...] = get_args(TableName)


@dataclass(frozen=True, slots=True)
class TableSpec:
    name: TableName
    partition_key: str
    sort_key: str | None = None
    ttl_attribute: str | None = None  # epoch seconds; DynamoDB may delete up to 48 hours late (data.md section 1)


TABLES: tuple[TableSpec, ...] = (
    TableSpec("shops", "shop_id"),
    TableSpec("accounts", "phone"),
    TableSpec("products", "shop_id", "product_id"),
    TableSpec("orders", "shop_id", "order_code"),
    TableSpec("requests", "shop_id", "request_id"),
    TableSpec("capture_sessions", "request_id", ttl_attribute="ttl"),
    TableSpec("handoffs", "token_hash", ttl_attribute="ttl"),
    TableSpec("audit_log", "request_id", "at_event"),
    TableSpec("counters", "counter_key", ttl_attribute="ttl"),
)


def create_tables(client: DynamoDBClient, prefix: str) -> list[str]:
    """Create all 9 tables as `{prefix}{name}` and return their physical names. For tests (moto)."""
    created: list[str] = []
    for spec in TABLES:
        name = f"{prefix}{spec.name}"
        key_schema: list[KeySchemaElementTypeDef] = [{"AttributeName": spec.partition_key, "KeyType": "HASH"}]
        if spec.sort_key is not None:
            key_schema.append({"AttributeName": spec.sort_key, "KeyType": "RANGE"})
        client.create_table(
            TableName=name,
            AttributeDefinitions=[{"AttributeName": key["AttributeName"], "AttributeType": "S"} for key in key_schema],
            KeySchema=key_schema,
            BillingMode="PAY_PER_REQUEST",
        )
        if spec.ttl_attribute is not None:
            client.get_waiter("table_exists").wait(TableName=name)  # TTL can only be set on an active table
            client.update_time_to_live(
                TableName=name,
                TimeToLiveSpecification={"Enabled": True, "AttributeName": spec.ttl_attribute},
            )
        created.append(name)
    return created
