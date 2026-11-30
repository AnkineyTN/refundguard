"""Seller accounts and shops in DynamoDB (docs/contracts/data.md, tables `accounts` and `shops`).

A seller is one `accounts` row (keyed by phone number) and one `shops` row (keyed by shop id). They are written in a
single transaction, so a phone number never ends up with a shop it does not own, and a shop never exists without
its account.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from botocore.exceptions import ClientError

from app import clock, db, ids
from app.config import get_settings
from app.errors import phone_taken, unauthenticated
from app.schemas.generated import SellerProfile

# A taken shop id is retried with a new one. 31^8 ids make a second collision a freak event; the cap only stops a
# loop that something else (a transaction conflict that never clears) keeps alive.
MAX_REGISTER_ATTEMPTS = 5


class AccountWriteError(RuntimeError):
    """The account and shop could not be written after several tries."""


class DataError(RuntimeError):
    """A row is not what data.md says it is (a shop without its account). The message holds no row content."""


@dataclass(frozen=True, slots=True)
class Account:
    """A row of `accounts`. Personal fields stay out of `repr`, so they cannot slip into a log line."""

    phone: str = field(repr=False)
    shop_id: str
    full_name: str = field(repr=False)
    email: str = field(repr=False)
    password_hash: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Shop:
    """A row of `shops`."""

    shop_id: str
    shop_name: str
    owner_phone: str = field(repr=False)
    is_demo: bool


# --------------------------------------------------------------------------------------------- register


def _cancellation_codes(error: ClientError) -> list[str] | None:
    """Per-item reasons of a cancelled transaction, in the order of its items; None for any other error."""
    if error.response.get("Error", {}).get("Code") != "TransactionCanceledException":
        return None
    reasons = error.response.get("CancellationReasons") or []
    return [str(reason.get("Code", "")) for reason in reasons]


def create_seller(*, phone: str, full_name: str, email: str, shop_name: str, password_hash: str) -> str:
    """Write the account and its shop and return the new shop id.

    Raises `409 phone_taken` when the phone number already has an account; nothing is written then. The two Puts are
    conditional (`attribute_not_exists`) and run in one `TransactWriteItems`: both are written or neither is.
    A shop id that is already taken cancels the transaction too, and a new id is drawn.

    The email is contact information kept on the account (data.md `accounts`); it is not a key and not unique.
    """
    client = db.dynamodb_client()
    created_at = clock.iso_utc(clock.now())
    for _ in range(MAX_REGISTER_ATTEMPTS):
        shop_id = ids.new_shop_id()
        items: list[Any] = [
            {
                "Put": {
                    "TableName": db.table_name("accounts"),
                    "Item": {
                        "phone": phone,
                        "shop_id": shop_id,
                        "full_name": full_name,
                        "email": email,
                        "password_hash": password_hash,
                        "created_at": created_at,
                    },
                    "ConditionExpression": "attribute_not_exists(#key)",
                    "ExpressionAttributeNames": {"#key": "phone"},
                }
            },
            {
                "Put": {
                    "TableName": db.table_name("shops"),
                    "Item": {
                        "shop_id": shop_id,
                        "shop_name": shop_name,
                        "owner_phone": phone,
                        "is_demo": False,
                        "created_at": created_at,
                    },
                    "ConditionExpression": "attribute_not_exists(#key)",
                    "ExpressionAttributeNames": {"#key": "shop_id"},
                }
            },
        ]
        try:
            client.transact_write_items(TransactItems=items)
        except ClientError as error:
            codes = _cancellation_codes(error)
            if codes is None:
                raise
            if codes and codes[0] == "ConditionalCheckFailed":
                raise phone_taken() from None
            continue  # the shop id was taken, or the transaction collided with another one: try a new id
        return shop_id
    raise AccountWriteError(f"could not write the account and shop in {MAX_REGISTER_ATTEMPTS} tries")


# -------------------------------------------------------------------------------------------- read rows


def find_account(phone: str) -> Account | None:
    item = db.get_item("accounts", {"phone": phone})
    if item is None:
        return None
    return Account(
        phone=item["phone"],
        shop_id=item["shop_id"],
        full_name=item["full_name"],
        email=item["email"],
        password_hash=item["password_hash"],
    )


def find_shop(shop_id: str) -> Shop | None:
    item = db.get_item("shops", {"shop_id": shop_id})
    if item is None:
        return None
    return Shop(
        shop_id=item["shop_id"],
        shop_name=item["shop_name"],
        owner_phone=item["owner_phone"],
        is_demo=bool(item.get("is_demo", False)),
    )


def shop_exists(shop_id: str) -> bool:
    """Whether the shop is there, reading nothing else about it."""
    return db.get_item("shops", {"shop_id": shop_id}, attributes=["shop_id"]) is not None


# ----------------------------------------------------------------------------------------- the profile


def shop_url(shop_id: str) -> str:
    """The fixed link of a shop, `{PUBLIC_BASE_URL}/s/{shop_id}` (api.md section 5, note on registration)."""
    return f"{get_settings().public_base_url}/s/{shop_id}"


def profile_of(account: Account) -> SellerProfile:
    """The profile of the seller who owns `account`. Its shop must exist."""
    shop = find_shop(account.shop_id)
    if shop is None:
        raise DataError("an account points to a shop that does not exist")
    return _profile(shop, account)


def profile_for_shop(shop_id: str) -> SellerProfile:
    """The profile of the seller who owns the shop. `401 unauthenticated` if the shop does not exist: a session for
    a shop that is gone is not a session."""
    shop = find_shop(shop_id)
    if shop is None:
        raise unauthenticated()
    account = find_account(shop.owner_phone)
    if account is None or account.shop_id != shop.shop_id:
        raise DataError("a shop has no account of its own")
    return _profile(shop, account)


def _profile(shop: Shop, account: Account) -> SellerProfile:
    return SellerProfile(
        shop_id=shop.shop_id,
        shop_name=shop.shop_name,
        full_name=account.full_name,
        phone=account.phone,
        email=account.email,
        shop_url=shop_url(shop.shop_id),
        is_demo=shop.is_demo,
    )
