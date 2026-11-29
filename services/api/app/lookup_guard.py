"""The order-lookup lock: 5 wrong order codes from one IP in 10 minutes lock that IP until the window ends
(docs/contracts/api.md section 2, data.md `counters`).

The counter is the item `lookup_fail#<ip_hash>#<floor(epoch / 600)>` with `count` and `ttl` (epoch seconds, 20
minutes). The IP address is only ever in it as a keyed hash (`ip_bucket` first cuts an IPv6 address to its /64, so a
machine that changes address inside one /64 keeps one counter).

- The window is the fixed 10 minutes `floor(epoch / 600)` names. A new window is a new item, so the lock ends by itself
  when the window does, and an old item that DynamoDB has not yet deleted is never read.
- A wrong code adds 1 (`record_failure`, one atomic `ADD`). From the 6th lookup on, right or wrong, the answer is
  `429 lookup_locked` until the window ends (`ensure_open`). The caller checks the lock BEFORE it looks the code up,
  so a locked IP learns nothing about which codes exist.
- Requests that overlap can each pass `ensure_open` before the first failure is written, so a burst may see a few
  more than 5 wrong codes. A lookup that fails costs a DynamoDB read and no model call, and the next lookup after the
  burst is locked, so this is accepted.
"""

from __future__ import annotations

import ipaddress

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


def ensure_open(ip_hash: str, now_s: int) -> None:
    """Raise `429 lookup_locked` when this IP has already had `MAX_FAILURES` wrong codes in the current window."""
    item = db.get_item("counters", _key(ip_hash, now_s))
    if item is not None and item.get("count", 0) >= MAX_FAILURES:
        window_end = (_window(now_s) + 1) * WINDOW_S
        raise lookup_locked(max(1, window_end - now_s))


def record_failure(ip_hash: str, now_s: int) -> None:
    """Count one wrong order code for this IP in the current window."""
    db.dynamodb_client().update_item(
        TableName=db.table_name("counters"),
        Key=_key(ip_hash, now_s),
        UpdateExpression="ADD #c :one SET #ttl = :ttl",
        ExpressionAttributeNames={"#c": "count", "#ttl": "ttl"},
        ExpressionAttributeValues={":one": 1, ":ttl": now_s + COUNTER_TTL_S},
    )
