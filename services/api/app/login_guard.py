"""The login lock: 5 wrong passwords for one phone number lock it for 15 minutes
(docs/contracts/api.md section 2, data.md `counters`).

The counter is the item `login_fail#<phone_hash>` with `count`, `locked_until` and `ttl` (epoch seconds). The phone
number is only ever in it as a keyed hash.

An attempt is counted BEFORE its password is checked, with one atomic `ADD`; a correct password then deletes the
counter. Counting first is what makes the limit hold when requests overlap: checking a password takes ~100 ms
(scrypt), and requests that arrive meanwhile each take their own number, so no more than `MAX_ATTEMPTS` passwords are
ever checked per window. Counting after the check would let a burst of parallel guesses all run before the first
failure was written.

- Window: opens with the first attempt and ends 15 minutes after the latest one (`ttl` = `locked_until`). DynamoDB
  may keep an expired item for up to 48 hours (data.md section 1), so the clock is compared here, not trusted to TTL.
  `locked_until` is written with every attempt, as the end of the window; it means "locked until" only once `count`
  has reached `MAX_ATTEMPTS`.
- Locked: the window holds `MAX_ATTEMPTS` attempts. The 5th attempt may still be the right password; when it is
  wrong, or when any later attempt arrives inside the window, the answer is `429 login_locked`.
- Unknown phone numbers are counted the same way, so the lock reveals nothing about who has an account.
"""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from app import db
from app.errors import login_locked

MAX_ATTEMPTS = 5
LOCK_S = 15 * 60
_MAX_TRIES = 3  # two are enough in practice: one lost race, then the retry

_NAMES = {"#c": "count", "#ttl": "ttl", "#lu": "locked_until"}


class LoginCounterError(RuntimeError):
    """An attempt could not be counted (the item kept changing under us). The login fails closed, as a 500."""


def _key(phone_hash: str) -> dict[str, Any]:
    return {"counter_key": f"login_fail#{phone_hash}"}


def _condition_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def count_attempt(phone_hash: str, now_s: int) -> int:
    """Count one login attempt and return its number in the current window, 1 to `MAX_ATTEMPTS`.

    Raises `429 login_locked` when the window already holds `MAX_ATTEMPTS` attempts.
    """
    client = db.dynamodb_client()
    table = db.table_name("counters")
    key = _key(phone_hash)
    until = now_s + LOCK_S
    for _ in range(_MAX_TRIES):
        # 1. A window is open and has room: add this attempt to it, atomically.
        try:
            added: Any = client.update_item(
                TableName=table,
                Key=key,
                UpdateExpression="ADD #c :one SET #ttl = :until, #lu = :until",
                ConditionExpression="attribute_exists(counter_key) AND #ttl > :now AND #c < :max",
                ExpressionAttributeNames=_NAMES,
                ExpressionAttributeValues={":one": 1, ":until": until, ":now": now_s, ":max": MAX_ATTEMPTS},
                ReturnValues="UPDATED_NEW",
            )
            return int(added["Attributes"]["count"])
        except ClientError as error:
            if not _condition_failed(error):
                raise
        # 2. There is no window (none yet, or the last one is over): this attempt opens a new one.
        try:
            client.update_item(
                TableName=table,
                Key=key,
                UpdateExpression="SET #c = :one, #ttl = :until, #lu = :until",
                ConditionExpression="attribute_not_exists(counter_key) OR #ttl <= :now",
                ExpressionAttributeNames=_NAMES,
                ExpressionAttributeValues={":one": 1, ":until": until, ":now": now_s},
            )
            return 1
        except ClientError as error:
            if not _condition_failed(error):
                raise
        # 3. The window is open and full, or another request changed the item between 1 and 2. Look at it.
        item = db.get_item("counters", key)
        if item is not None and item["ttl"] > now_s and item["count"] >= MAX_ATTEMPTS:
            raise login_locked(max(1, item.get("locked_until", item["ttl"]) - now_s))
    raise LoginCounterError("could not count a login attempt")


def forget(phone_hash: str) -> None:
    """A correct login clears the counter."""
    db.dynamodb_client().delete_item(TableName=db.table_name("counters"), Key=_key(phone_hash))
