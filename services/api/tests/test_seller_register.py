"""POST /api/seller/register (api.md endpoint 1): a shop and an account in one transaction, then a session cookie."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app import db, ids
from tests.conftest import TEST_SESSION_KEY
from tests.contract_schema import assert_matches_schema, schema_errors
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import (
    EMAIL,
    FULL_NAME,
    OTHER_EMAIL,
    OTHER_PASSWORD,
    OTHER_PHONE,
    PASSWORD,
    PHONE,
    SHOP_NAME,
    b64url_decode,
    call,
    cookie_attributes,
    cookie_value,
    craft_cookie,
    login,
    payload_of,
    register,
    register_body,
    set_cookie,
    split_cookie,
)

pytestmark = pytest.mark.usefixtures("tables", "session_key", "fake_clock")

SHOP_ID = re.compile(r"[a-hjkmnp-z2-9]{8}")
PASSWORD_HASH = re.compile(r"scrypt\$16384\$8\$1\$[A-Za-z0-9+/]{22}==\$[A-Za-z0-9+/]{43}=")


def scan(name: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in db.table(name).scan()["Items"]]


# ------------------------------------------------------------------------------------------------ 201


def test_register_is_201_and_the_body_is_a_seller_profile() -> None:
    response = register()
    assert response["statusCode"] == 201
    assert response["headers"]["Content-Type"] == "application/json; charset=utf-8"
    body = json_body(response)
    assert_matches_schema("seller_profile", body)
    assert schema_errors("seller_profile", body) == []
    assert SHOP_ID.fullmatch(body["shop_id"])
    assert body == {
        "shop_id": body["shop_id"],
        "shop_name": SHOP_NAME,
        "full_name": FULL_NAME,
        "phone": PHONE,
        "email": EMAIL,
        "shop_url": f"http://localhost:5173/s/{body['shop_id']}",
        "is_demo": False,
    }
    assert "Gốm Lan Bát Tràng" in response["body"]  # UTF-8 on the wire


def test_the_shop_url_uses_public_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://d1abcd2efgh3ij.cloudfront.net/")
    body = json_body(register())
    assert body["shop_url"] == f"https://d1abcd2efgh3ij.cloudfront.net/s/{body['shop_id']}"
    assert_matches_schema("seller_profile", body)


def test_the_password_is_not_in_the_response() -> None:
    response = register()
    assert PASSWORD not in response["body"]
    assert "password" not in json_body(response)


# --------------------------------------------------------------------------------------------- cookie


def test_register_sets_the_seller_cookie_with_the_attributes_of_api_md() -> None:
    response = register()
    header = set_cookie(response)
    assert header.startswith("tk_seller=")
    assert cookie_attributes(header) == {"Max-Age=604800", "Path=/api/seller", "HttpOnly", "Secure", "SameSite=Lax"}
    assert "Domain" not in header
    assert response["headers"].get("Set-Cookie") is None  # API Gateway v2 takes cookies from the `cookies` list


def test_the_cookie_value_follows_api_md(session_key: bytes, fake_clock: FakeClock) -> None:
    response = register()
    shop_id = json_body(response)["shop_id"]
    value = cookie_value(response)
    payload_part, dot, signature_part = value.partition(".")
    assert dot == "."
    raw = b64url_decode(payload_part)
    assert json.loads(raw) == {"v": 1, "typ": "seller", "shop_id": shop_id, "exp": fake_clock.epoch_s + 7 * 86400}
    # Signature: HMAC-SHA256 of the payload bytes with the key from SSM, computed here without the app.
    assert b64url_decode(signature_part) == hmac.new(session_key, raw, hashlib.sha256).digest()
    assert payload_of(value)["shop_id"] == shop_id
    assert split_cookie(value)[0] == raw


def test_the_cookie_is_not_signed_with_anything_but_the_ssm_key(session_key: bytes) -> None:
    value = cookie_value(register())
    payload = payload_of(value)
    assert value == craft_cookie(payload, session_key)
    assert value != craft_cookie(payload, b"some-other-key-some-other-key-0000")


def test_the_hmac_key_is_the_32_decoded_bytes_and_not_the_text_in_ssm(session_key: bytes) -> None:
    """The parameter holds base64 text (infra.md section 6); signing with that text would be a different key."""
    value = cookie_value(register())
    payload = payload_of(value)
    assert len(session_key) == 32
    assert value == craft_cookie(payload, session_key)
    assert value != craft_cookie(payload, TEST_SESSION_KEY.encode("ascii"))


# ------------------------------------------------------------------------------------------ the tables


def test_register_writes_the_account_and_the_shop_as_in_data_md(fake_clock: FakeClock) -> None:
    shop_id = json_body(register())["shop_id"]
    accounts, shops = scan("accounts"), scan("shops")
    assert len(accounts) == 1 and len(shops) == 1
    assert set(accounts[0]) == {"phone", "shop_id", "full_name", "email", "password_hash", "created_at"}
    assert set(shops[0]) == {"shop_id", "shop_name", "owner_phone", "is_demo", "created_at"}
    assert accounts[0]["phone"] == PHONE
    assert accounts[0]["shop_id"] == shop_id
    assert accounts[0]["full_name"] == FULL_NAME
    assert accounts[0]["email"] == EMAIL
    assert shops[0] == {
        "shop_id": shop_id,
        "shop_name": SHOP_NAME,
        "owner_phone": PHONE,
        "is_demo": False,
        "created_at": "2026-11-29T08:00:00.000Z",
    }
    assert accounts[0]["created_at"] == "2026-11-29T08:00:00.000Z"
    assert isinstance(shops[0]["is_demo"], bool)


def test_the_password_is_stored_only_as_a_scrypt_hash() -> None:
    register()
    stored = scan("accounts")[0]["password_hash"]
    assert PASSWORD_HASH.fullmatch(stored)
    assert stored != PASSWORD
    everything = json.dumps(scan("accounts") + scan("shops") + scan("counters"), ensure_ascii=False, default=str)
    assert PASSWORD not in everything
    # Recomputed without the app: the hash is scrypt(password, salt) with the documented parameters.
    _, _, _, _, salt_b64, digest_b64 = stored.split("$")
    salt, digest = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    assert digest == hashlib.scrypt(PASSWORD.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def test_two_accounts_with_the_same_password_have_different_hashes() -> None:
    register()
    register(phone=OTHER_PHONE, shop_name="Shop khác")
    hashes = {item["password_hash"] for item in scan("accounts")}
    assert len(hashes) == 2


def test_every_shop_gets_its_own_id_and_cookie() -> None:
    first, second = register(), register(phone=OTHER_PHONE, shop_name="Shop khác")
    assert first["statusCode"] == second["statusCode"] == 201
    assert json_body(first)["shop_id"] != json_body(second)["shop_id"]
    assert cookie_value(first) != cookie_value(second)
    assert {item["shop_id"] for item in scan("shops")} == {json_body(first)["shop_id"], json_body(second)["shop_id"]}


def test_register_writes_nothing_else() -> None:
    register()
    for name in ("products", "orders", "requests", "capture_sessions", "handoffs", "audit_log", "counters"):
        assert scan(name) == []


# ----------------------------------------------------------------------------------------------- the email


def test_the_email_is_stored_with_the_account_and_comes_back_in_the_profile() -> None:
    response = register(email="chu.shop+gom@example.org")
    assert response["statusCode"] == 201
    assert json_body(response)["email"] == "chu.shop+gom@example.org"
    assert_matches_schema("seller_profile", json_body(response))
    [account] = scan("accounts")
    assert account["email"] == "chu.shop+gom@example.org"
    assert "email" not in scan("shops")[0]  # data.md: the shop row has no email, the account has


@pytest.mark.parametrize(
    "typed", ["  shop.gomsu@example.com", "shop.gomsu@example.com \n", "\t shop.gomsu@example.com\t"]
)
def test_spaces_around_the_email_are_400_because_the_api_does_not_trim_it(typed: str) -> None:
    """Unlike the names, the email is checked as sent: the schema allows no space in an address and the web trims the
    field before sending (api.md section 1), so the schema stays the only gate, as for `buyer_email`."""
    response = register(email=typed)
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert "email" in {item["field"] for item in json_body(response)["error"]["details"]["fields"]}
    assert scan("accounts") == []


@pytest.mark.parametrize("email", ["a@b.co", "a" * 249 + "@b.co"])
def test_an_email_of_6_or_254_characters_is_accepted(email: str) -> None:
    """The two edges of common.schema.json#/$defs/email (6 to 254); 5 and 255 are refused in test_seller_validation."""
    assert len(email) in (6, 254)
    response = register(email=email)
    assert response["statusCode"] == 201
    assert json_body(response)["email"] == email
    assert scan("accounts")[0]["email"] == email


def test_the_email_is_contact_information_and_not_an_identity() -> None:
    """Two shops may give the same address (a person with two shops); the phone is what stays unique."""
    first = register()
    second = register(phone=OTHER_PHONE, shop_name="Shop khác", email=EMAIL)
    assert first["statusCode"] == second["statusCode"] == 201
    assert [item["email"] for item in scan("accounts")] == [EMAIL, EMAIL]
    assert json_body(first)["shop_id"] != json_body(second)["shop_id"]


def test_a_taken_phone_does_not_change_the_email_on_file() -> None:
    register()
    again = register(email=OTHER_EMAIL, password=OTHER_PASSWORD)
    assert again["statusCode"] == 409
    assert [item["email"] for item in scan("accounts")] == [EMAIL]


def test_the_email_is_in_no_other_place() -> None:
    """Only the account row holds it: not the shop row, not the counters, not the session cookie."""
    response = register()
    login(PHONE, "sai-mat-khau")  # makes a counter item
    everything = json.dumps(scan("shops") + scan("counters"), ensure_ascii=False, default=str)
    assert EMAIL not in everything
    assert set(payload_of(cookie_value(response))) == {"v", "typ", "shop_id", "exp"}
    assert EMAIL not in set_cookie(response)


# ------------------------------------------------------------------------------------- the phone is unique


def test_a_second_registration_with_the_same_phone_is_409_phone_taken() -> None:
    first = register()
    second = register(shop_name="Shop khác", full_name="Người khác", password=OTHER_PASSWORD)
    assert first["statusCode"] == 201
    assert second["statusCode"] == 409
    assert error_code(second) == "phone_taken"
    assert_matches_schema("api_error_response", json_body(second))
    assert json_body(second)["error"]["message_vi"]
    assert "cookies" not in second  # no session for the loser


def test_a_taken_phone_leaves_no_orphan_shop_and_no_second_account() -> None:
    first_shop = json_body(register())["shop_id"]
    register(shop_name="Shop khác", full_name="Người khác", password=OTHER_PASSWORD)
    assert [item["shop_id"] for item in scan("shops")] == [first_shop]
    accounts = scan("accounts")
    assert len(accounts) == 1
    assert accounts[0]["shop_id"] == first_shop
    assert accounts[0]["full_name"] == FULL_NAME
    assert not any(item["shop_name"] == "Shop khác" for item in scan("shops"))


def test_the_first_account_keeps_its_own_password_after_a_taken_phone() -> None:
    register()
    register(password=OTHER_PASSWORD)
    assert login(PHONE, PASSWORD)["statusCode"] == 200
    assert login(PHONE, OTHER_PASSWORD)["statusCode"] == 401


def test_the_taken_phone_answer_does_not_echo_anything_private() -> None:
    register()
    second = register(password=OTHER_PASSWORD)
    for private in (PHONE, PASSWORD, OTHER_PASSWORD, FULL_NAME):
        assert private not in second["body"]


def test_a_cancelled_transaction_that_is_not_a_condition_failure_is_retried_then_a_500(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A transaction conflict is not "phone taken": retry a few times, never report the wrong thing."""
    calls: list[int] = []
    client = db.dynamodb_client()
    real = client.transact_write_items

    def conflict(**kwargs: Any) -> Any:
        calls.append(1)
        raise ClientError(
            {
                "Error": {"Code": "TransactionCanceledException", "Message": "Transaction cancelled"},
                "CancellationReasons": [{"Code": "TransactionConflict"}, {"Code": "TransactionConflict"}],
            },
            "TransactWriteItems",
        )

    monkeypatch.setattr(client, "transact_write_items", conflict)
    response = register()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert 1 < len(calls) <= 6
    monkeypatch.setattr(client, "transact_write_items", real)
    assert scan("accounts") == [] and scan("shops") == []


def test_a_transaction_conflict_that_clears_on_retry_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    client = db.dynamodb_client()
    real = client.transact_write_items
    attempts: list[int] = []

    def flaky(**kwargs: Any) -> Any:
        attempts.append(1)
        if len(attempts) == 1:
            raise ClientError(
                {
                    "Error": {"Code": "TransactionCanceledException", "Message": "Transaction cancelled"},
                    "CancellationReasons": [{"Code": "TransactionConflict"}, {"Code": "None"}],
                },
                "TransactWriteItems",
            )
        return real(**kwargs)

    monkeypatch.setattr(client, "transact_write_items", flaky)
    assert register()["statusCode"] == 201
    assert len(attempts) == 2
    assert len(scan("accounts")) == 1 and len(scan("shops")) == 1


def test_a_failure_other_than_a_cancelled_transaction_is_a_500_and_leaves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = db.dynamodb_client()

    def denied(**kwargs: Any) -> Any:
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "TransactWriteItems")

    monkeypatch.setattr(client, "transact_write_items", denied)
    response = register()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert "cookies" not in response


# ------------------------------------------------------------------------------------ transaction shape


def test_the_account_and_the_shop_are_written_in_one_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []
    client = db.dynamodb_client()
    real = client.transact_write_items

    def spy(**kwargs: Any) -> Any:
        seen.append(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(client, "transact_write_items", spy)
    register()
    assert len(seen) == 1
    items = seen[0]["TransactItems"]
    assert len(items) == 2
    by_table = {item["Put"]["TableName"]: item["Put"] for item in items}
    assert set(by_table) == {"tk-test-accounts", "tk-test-shops"}
    # Each Put refuses to overwrite a row: attribute_not_exists on its own partition key (data.md `accounts`, `shops`).
    assert guarded_attribute(by_table["tk-test-accounts"]) == "phone"
    assert guarded_attribute(by_table["tk-test-shops"]) == "shop_id"


def guarded_attribute(put: dict[str, Any]) -> str:
    """The attribute that a Put's `attribute_not_exists(...)` condition guards, with a #placeholder resolved."""
    found = re.fullmatch(r"attribute_not_exists\((.+)\)", put["ConditionExpression"])
    assert found is not None, put["ConditionExpression"]
    return str(put.get("ExpressionAttributeNames", {}).get(found[1], found[1]))


# ------------------------------------------------------------------------------------------- shop ids


def test_a_taken_shop_id_is_replaced_by_a_new_one(monkeypatch: pytest.MonkeyPatch) -> None:
    db.table("shops").put_item(
        Item={"shop_id": "aaaaaaaa", "shop_name": "Có sẵn", "owner_phone": OTHER_PHONE, "is_demo": False}
    )
    candidates = iter(["aaaaaaaa", "aaaaaaaa", "bbbbbbbb"])
    monkeypatch.setattr(ids, "new_shop_id", lambda: next(candidates))
    response = register()
    assert response["statusCode"] == 201
    assert json_body(response)["shop_id"] == "bbbbbbbb"
    # The failed attempts left nothing behind: one account, and the old shop untouched.
    assert len(scan("accounts")) == 1
    assert {item["shop_id"] for item in scan("shops")} == {"aaaaaaaa", "bbbbbbbb"}
    assert next(item for item in scan("shops") if item["shop_id"] == "aaaaaaaa")["shop_name"] == "Có sẵn"


def test_a_shop_id_that_is_always_taken_ends_in_a_500_with_nothing_written(monkeypatch: pytest.MonkeyPatch) -> None:
    db.table("shops").put_item(
        Item={"shop_id": "aaaaaaaa", "shop_name": "Có sẵn", "owner_phone": OTHER_PHONE, "is_demo": False}
    )
    asked: list[int] = []

    def always_taken() -> str:
        asked.append(1)
        return "aaaaaaaa"

    monkeypatch.setattr(ids, "new_shop_id", always_taken)
    response = register()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert 1 < len(asked) <= 10  # tried again a few times, then gave up
    assert scan("accounts") == []
    assert len(scan("shops")) == 1


def test_a_taken_phone_is_reported_even_when_the_shop_id_also_collides(monkeypatch: pytest.MonkeyPatch) -> None:
    first_shop = json_body(register())["shop_id"]
    monkeypatch.setattr(ids, "new_shop_id", lambda: first_shop)  # both conditions fail in the same transaction
    response = register(password=OTHER_PASSWORD)
    assert response["statusCode"] == 409
    assert error_code(response) == "phone_taken"


# ------------------------------------------------------------------------------------------ the input


@pytest.mark.parametrize(
    "changes",
    [
        {"phone": "+84912345678"},
        {"password": "1234567"},
        {"full_name": ""},
        {"shop_name": " "},
        {"shop_id": "k7m4q2xa"},
        {"email": "Shop.Gomsu@Example.com"},
        {"email": "not an email"},
        {"email": "  "},
    ],
)
def test_a_refused_body_writes_nothing_and_sets_no_cookie(changes: dict[str, Any]) -> None:
    """The refusals themselves are in test_seller_validation.py; here: nothing is left behind."""
    response = call("POST", "/api/seller/register", body={**register_body(), **changes})
    assert response["statusCode"] == 400
    assert "cookies" not in response
    for name in ("accounts", "shops", "counters"):
        assert scan(name) == []


def test_the_password_boundaries_are_8_and_72_characters() -> None:
    assert register(password="x" * 8)["statusCode"] == 201
    assert register(phone=OTHER_PHONE, password="y" * 72)["statusCode"] == 201


def test_names_are_stored_without_surrounding_spaces() -> None:
    body = json_body(register(shop_name="  Gốm Lan  ", full_name="\tNguyễn Thị Lan \n"))
    assert body["shop_name"] == "Gốm Lan"
    assert body["full_name"] == "Nguyễn Thị Lan"
    assert scan("shops")[0]["shop_name"] == "Gốm Lan"
    assert scan("accounts")[0]["full_name"] == "Nguyễn Thị Lan"
    assert_matches_schema("seller_profile", body)


def test_the_password_is_stored_exactly_as_typed_spaces_included() -> None:
    register(password="  khoang trang  ")
    assert login(PHONE, "  khoang trang  ")["statusCode"] == 200
    assert login(PHONE, "khoang trang")["statusCode"] == 401


def test_a_new_seller_can_log_in_straight_away() -> None:
    registered = json_body(register())
    logged_in = login()
    assert logged_in["statusCode"] == 200
    assert json_body(logged_in) == registered
