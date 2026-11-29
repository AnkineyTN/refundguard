"""The order-lookup lock: 5 wrong order codes from one IP in 10 minutes lock that IP until the window ends
(docs/contracts/api.md section 2, data.md `counters`).

The counter is the item `lookup_fail#<ip_hash>#<floor(epoch / 600)>` with `count` and `ttl` (epoch seconds, 20
minutes). The IP address is only ever in it as a keyed hash (`ip_bucket` first cuts an IPv6 address to its /64, so a
machine that changes address inside one /64 keeps one counter).

- The window is the fixed 10 minutes `floor(epoch / 600)` names. A new window is a new item, so the lock ends by itself
  when the window does, and an old item that DynamoDB has not yet deleted is never read.
- A lookup takes a place BEFORE the code is looked up (`reserve`: one atomic conditional `ADD`, refused once the
  window holds 5). A wrong code keeps its place, so it counts as a failure; a right code gives it back (`release`).
  Reserving first is what makes the limit hold when lookups overlap (every Lambda invocation is a request of its own):
  checking the count and adding to it in two steps would let a burst all pass the check before any was counted.
  From the 6th place on, right or wrong, the answer is `429 lookup_locked` until the window ends, and a locked IP
  learns nothing about which codes exist."""

from __future__ import annotations

import ipaddress

from botocore.exceptions import ClientError

from app import db
from app.errors import lookup_locked

WINDOW_S = 10 * 60
MAX_FAILURES = 5
COUNTER_TTL_S = 20 * 60

_NO_IP = "unknown"  # a request with no readable address shares one counter: it is limited, not let through


def ip_bucket(ip: str | None) -> str:
    """The string that stands for the client in the counter: the address itself for IPv4, its /64 for IPv6.

    An IPv4-mapped IPv6 address (`::ffff:1.2.3.4`) counts as the IPv4 address it carries.
    """
    if not ip:
        return _NO_IP
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return _NO_IP
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return str(address)


def _window(now_s: int) -> int:
    return now_s // WINDOW_S


def _key(ip_hash: str, now_s: int) -> dict[str, str]:
    return {"counter_key": f"lookup_fail#{ip_hash}#{_window(now_s)}"}


def _condition_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def reserve(ip_hash: str, now_s: int) -> None:
    """Take one of this IP's `MAX_FAILURES` places in the current window, BEFORE the order code is looked up.

    One atomic conditional `ADD`: when the window already holds `MAX_FAILURES` places, raises `429 lookup_locked`.
    A wrong code keeps its place (it is a failure); a right one gives it back with `release`.
    """
    try:
        db.dynamodb_client().update_item(
            TableName=db.table_name("counters"),
            Key=_key(ip_hash, now_s),
            UpdateExpression="ADD #c :one SET #ttl = :ttl",
            ConditionExpression="attribute_not_exists(#c) OR #c < :max",
            ExpressionAttributeNames={"#c": "count", "#ttl": "ttl"},
            ExpressionAttributeValues={":one": 1, ":ttl": now_s + COUNTER_TTL_S, ":max": MAX_FAILURES},
        )
    except ClientError as error:
        if not _condition_failed(error):
            raise
        window_end = (_window(now_s) + 1) * WINDOW_S
        raise lookup_locked(max(1, window_end - now_s)) from None


def release(ip_hash: str, now_s: int) -> None:
    """Give back the place `reserve` took: the order code was right, so it is not a failure.

    `now_s` must be the time given to `reserve`, so that the same window is addressed.
    """
    db.dynamodb_client().update_item(
        TableName=db.table_name("counters"),
        Key=_key(ip_hash, now_s),
        UpdateExpression="ADD #c :minus",
        ExpressionAttributeNames={"#c": "count"},
        ExpressionAttributeValues={":minus": -1},
    )
