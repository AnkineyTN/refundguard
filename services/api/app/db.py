"""DynamoDB access.

- `table_name("orders")` is `{TABLE_PREFIX}orders`; `table("orders")` is the boto3 Table bound to that name.
- One boto3 resource, and its client, is built per Lambda container and reused by every invocation.
  `dynamodb_client()` is the resource's own client, which takes plain Python values (no `{"S": ...}` wrappers),
  so it also serves `transact_write_items` and `update_item`.
- boto3 returns every number as `Decimal`. data.md allows integers only, so reads go through `decimals_to_int`;
  `get_item` already does.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from decimal import Decimal
from functools import cache
from typing import TYPE_CHECKING, Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

from app.config import get_settings
from app.tables import TABLE_NAMES, TableName

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient
    from mypy_boto3_dynamodb.service_resource import DynamoDBServiceResource, Table

# The Lambda has 29 seconds in total. A single-item DynamoDB call takes milliseconds, so fail fast and retry
# a little: 3 attempts of at most 2 s to connect and 5 s to read stay well inside the budget.
_CLIENT_CONFIG = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 3, "mode": "standard"})


@cache
def _resource(region: str) -> DynamoDBServiceResource:
    return boto3.resource("dynamodb", region_name=region, config=_CLIENT_CONFIG)


def reset_cache() -> None:
    """Forget the cached boto3 objects. Tests call this so each one builds its client inside its own moto context."""
    _resource.cache_clear()


def dynamodb_resource() -> DynamoDBServiceResource:
    return _resource(get_settings().aws_region)


def dynamodb_client() -> DynamoDBClient:
    return dynamodb_resource().meta.client


def table_name(name: TableName) -> str:
    """The physical table name for a logical one, e.g. `orders` -> `tk-prod-orders`."""
    if name not in TABLE_NAMES:
        raise ValueError(f"unknown table: {name!r}")
    return f"{get_settings().table_prefix}{name}"


def table(name: TableName) -> Table:
    return dynamodb_resource().Table(table_name(name))


def decimals_to_int(value: Any) -> Any:
    """Copy of `value` with every `Decimal` replaced by an `int`, through dicts, lists and sets.

    A number with a fractional part cannot be read as an integer: data.md stores integers only, so that is a data
    error and raises ValueError.
    """
    if isinstance(value, Decimal):
        try:
            numerator, denominator = value.as_integer_ratio()
        except (ValueError, OverflowError) as error:  # NaN and Infinity
            raise ValueError("DynamoDB number is not a finite integer") from error
        if denominator != 1:
            raise ValueError("DynamoDB number is not an integer (data.md stores integers only)")
        return numerator
    if isinstance(value, dict):
        return {key: decimals_to_int(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decimals_to_int(item) for item in value]
    if isinstance(value, set):
        return {decimals_to_int(item) for item in value}
    return value


def get_item(
    name: TableName,
    key: Mapping[str, str],
    *,
    attributes: Sequence[str] | None = None,
    consistent: bool = True,
) -> dict[str, Any] | None:
    """One item by its full key, with numbers as `int`, or None.

    `attributes` limits what DynamoDB sends back (placeholders keep reserved words such as `name` and `status`
    safe). Reads are strongly consistent by default: a shop or order created a moment ago must be found.
    """
    params: dict[str, Any] = {"Key": dict(key), "ConsistentRead": consistent}
    if attributes:
        placeholders = {f"#a{index}": attribute for index, attribute in enumerate(attributes)}
        params["ProjectionExpression"] = ", ".join(placeholders)
        params["ExpressionAttributeNames"] = placeholders
    item = table(name).get_item(**params).get("Item")
    return None if item is None else decimals_to_int(dict(item))


_BATCH_GET_LIMIT = 100  # keys per BatchGetItem call
_BATCH_GET_BACKOFF_S = 0.05  # 50 ms, doubled before each further round
_BATCH_GET_ROUNDS = 4  # a few rounds for keys DynamoDB hands back as unprocessed, then give up


class BatchGetError(RuntimeError):
    """DynamoDB kept leaving some keys unprocessed. The message holds no key."""


def query_by_shop(
    name: TableName,
    shop_id: str,
    *,
    attributes: Sequence[str] | None = None,
    only: Any = None,
    newest_first: bool = False,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Every item of a table whose partition key is `shop_id`, with numbers as `int`.

    `only` is a boto3 condition (for example `Attr("is_sample").eq(True)`) applied by DynamoDB after the read.
    `newest_first` reads the sort key from high to low (a ULID sort key is then newest first). `limit` stops
    after that many items. Pages are followed to the end; strongly consistent.
    """
    params: dict[str, Any] = {
        "KeyConditionExpression": Key("shop_id").eq(shop_id),
        "ScanIndexForward": not newest_first,
        "ConsistentRead": True,
    }
    if only is not None:
        params["FilterExpression"] = only
    if attributes:
        placeholders = {f"#a{index}": attribute for index, attribute in enumerate(attributes)}
        params["ProjectionExpression"] = ", ".join(placeholders)
        params["ExpressionAttributeNames"] = placeholders
    found: list[dict[str, Any]] = []
    while True:
        page = table(name).query(**params)
        found.extend(decimals_to_int(dict(item)) for item in page.get("Items", []))
        if limit is not None and len(found) >= limit:
            return found[:limit]
        last = page.get("LastEvaluatedKey")
        if not last:
            return found
        params["ExclusiveStartKey"] = last


def batch_get(name: TableName, keys: Sequence[Mapping[str, str]]) -> list[dict[str, Any]]:
    """The items stored under `keys` (those that exist, in no particular order), as one `BatchGetItem` for up to
    100 keys. Keys DynamoDB leaves unprocessed are asked for again a few times; if some are still left,
    `BatchGetError`. Duplicate keys are asked for once."""
    unique = list({tuple(sorted(key.items())): dict(key) for key in keys}.values())
    found: list[dict[str, Any]] = []
    physical = table_name(name)
    client: Any = dynamodb_client()
    for start in range(0, len(unique), _BATCH_GET_LIMIT):
        pending: list[dict[str, str]] = unique[start : start + _BATCH_GET_LIMIT]
        for attempt in range(_BATCH_GET_ROUNDS):
            if attempt:
                time.sleep(_BATCH_GET_BACKOFF_S * 2 ** (attempt - 1))  # unprocessed keys: wait, then ask again
            response = client.batch_get_item(RequestItems={physical: {"Keys": pending, "ConsistentRead": True}})
            found.extend(decimals_to_int(dict(item)) for item in response.get("Responses", {}).get(physical, []))
            pending = response.get("UnprocessedKeys", {}).get(physical, {}).get("Keys", [])
            if not pending:
                break
        else:
            raise BatchGetError("BatchGetItem left keys unprocessed")
    return found
