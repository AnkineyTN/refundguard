"""POST /api/seller/login (api.md endpoint 2): scrypt check, one answer for every kind of wrong credential,
and a 15-minute lock after 5 wrong passwords for the same phone number (api.md section 2)."""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from app import crypto, db
from app.main import handler
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import (
    EMAIL,
    OTHER_EMAIL,
    OTHER_PASSWORD,
    OTHER_PHONE,
    PASSWORD,
    PHONE,
    call,
    cookie_attributes,
    cookie_value,
    keyed_hash,
    login,
    make_seller,
    payload_of,
    register,
    set_cookie,
)

pytestmark = pytest.mark.usefixtures("tables", "session_key", "fake_clock")

UNKNOWN_PHONE = "0900000001"
LOCK_S = 15 * 60


def counter(session_key: bytes, phone: str = PHONE) -> dict[str, Any] | None:
    return db.get_item("counters", {"counter_key": f"login_fail#{keyed_hash(session_key, phone)}"})


def wrong(times: int, phone: str = PHONE, password: str = "sai-mat-khau") -> list[dict[str, Any]]:
    return [login(phone, password) for _ in range(times)]


# ----------------------------------------------------------------------------------------------- success


def test_the_right_credentials_give_200_a_profile_and_a_cookie(fake_clock: FakeClock) -> None:
    registered = register()
    fake_clock.advance(3600)
    response = login()
    assert response["statusCode"] == 200
    body = json_body(response)
    assert_matches_schema("seller_profile", body)
    assert body == json_body(registered)
    assert body["email"] == EMAIL  # the login answer carries the email on file, like register and me
    header = set_cookie(response)
    assert cookie_attributes(header) == {"Max-Age=604800", "Path=/api/seller", "HttpOnly", "Secure", "SameSite=Lax"}
    payload = payload_of(cookie_value(response))
    assert payload == {"v": 1, "typ": "seller", "shop_id": body["shop_id"], "exp": fake_clock.epoch_s + 7 * 86400}


def test_the_email_is_not_a_way_to_log_in() -> None:
    """The email is contact information. Login is the phone number and the password, nothing else."""
    make_seller()
    for body in (
        {"phone": EMAIL, "password": PASSWORD},
        {"email": EMAIL, "password": PASSWORD},
        {"phone": PHONE, "email": OTHER_EMAIL, "password": PASSWORD},
    ):
        response = call("POST", "/api/seller/login", body=body)
        assert response["statusCode"] == 400
        assert "cookies" not in response


def test_the_profile_in_the_login_answer_has_the_email_of_that_account() -> None:
    make_seller()
    make_seller(phone=OTHER_PHONE, shop_name="Shop khác", password=OTHER_PASSWORD)
    assert json_body(login(PHONE, PASSWORD))["email"] == EMAIL
    assert json_body(login(OTHER_PHONE, OTHER_PASSWORD))["email"] == OTHER_EMAIL


def test_every_login_gets_a_fresh_cookie_for_the_same_shop(fake_clock: FakeClock) -> None:
    make_seller()
    first = login()
    fake_clock.advance(60)
    second = login()
    assert cookie_value(first) != cookie_value(second)  # a later exp
    assert payload_of(cookie_value(first))["shop_id"] == payload_of(cookie_value(second))["shop_id"]


def test_the_password_is_checked_against_the_stored_scrypt_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    make_seller()
    asked: list[tuple[str, str]] = []
    real = crypto.verify_password

    def spy(password: str, stored: str) -> bool:
        asked.append((password, stored))
        return real(password, stored)

    monkeypatch.setattr(crypto, "verify_password", spy)
    assert login()["statusCode"] == 200
    stored = db.get_item("accounts", {"phone": PHONE})
    assert stored is not None
    assert asked == [(PASSWORD, stored["password_hash"])]


def test_the_body_never_carries_the_password_or_a_hash() -> None:
    make_seller()
    response = login()
    assert PASSWORD not in response["body"]
    assert "scrypt" not in response["body"]


# ----------------------------------------------------------------------------- one answer for any wrong login


def test_a_wrong_password_is_401_invalid_credentials() -> None:
    make_seller()
    response = login(PHONE, "sai-mat-khau")
    assert response["statusCode"] == 401
    assert error_code(response) == "invalid_credentials"
    assert_matches_schema("api_error_response", json_body(response))
    assert json_body(response)["error"]["message_vi"]
    assert "cookies" not in response


def test_an_unknown_phone_gets_exactly_the_same_answer_as_a_wrong_password() -> None:
    make_seller()
    wrong_password = login(PHONE, "sai-mat-khau")
    unknown_phone = login(UNKNOWN_PHONE, PASSWORD)
    assert unknown_phone["statusCode"] == wrong_password["statusCode"] == 401
    assert unknown_phone["body"] == wrong_password["body"]  # same code, same message_vi, same details
    assert unknown_phone["headers"] == wrong_password["headers"]
    assert "cookies" not in unknown_phone and "cookies" not in wrong_password


def test_the_password_of_another_account_does_not_log_in() -> None:
    make_seller()
    make_seller(phone=OTHER_PHONE, shop_name="Shop khác", password=OTHER_PASSWORD)
    assert login(PHONE, OTHER_PASSWORD)["statusCode"] == 401
    assert login(OTHER_PHONE, PASSWORD)["statusCode"] == 401
    assert login(OTHER_PHONE, OTHER_PASSWORD)["statusCode"] == 200


@pytest.mark.parametrize("variant", ["0912345679", "0912345670", "0812345678"])
def test_a_neighbouring_phone_number_is_just_another_unknown_phone(variant: str) -> None:
    make_seller()
    assert error_code(login(variant, PASSWORD)) == "invalid_credentials"


def test_the_error_answers_never_repeat_the_phone_or_the_password() -> None:
    make_seller()
    for response in (login(PHONE, "sai-mat-khau"), login(UNKNOWN_PHONE, "mat-khau-la-9")):
        assert PHONE not in response["body"] and UNKNOWN_PHONE not in response["body"]
        assert "sai-mat-khau" not in response["body"] and "mat-khau-la-9" not in response["body"]


# ------------------------------------------------------- a login for an unknown phone still costs one scrypt


@pytest.fixture
def scrypt_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = hashlib.scrypt

    def counting(*args: Any, **kwargs: Any) -> bytes:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", counting)
    return calls


def test_a_login_runs_scrypt_exactly_once_whoever_the_phone_belongs_to(scrypt_calls: list[int]) -> None:
    make_seller()
    scrypt_calls.clear()
    login(PHONE, PASSWORD)  # known phone, right password
    assert len(scrypt_calls) == 1
    scrypt_calls.clear()
    login(PHONE, "sai-mat-khau")  # known phone, wrong password
    assert len(scrypt_calls) == 1
    scrypt_calls.clear()
    login(UNKNOWN_PHONE, PASSWORD)  # nobody has this phone: the work is done anyway
    assert len(scrypt_calls) == 1


def test_an_invalid_body_runs_no_scrypt(scrypt_calls: list[int]) -> None:
    call("POST", "/api/seller/login", body={"phone": "not-a-phone", "password": PASSWORD})
    assert scrypt_calls == []


# ---------------------------------------------------------------------------------------------- the lock


def test_attempts_one_to_four_are_401_and_the_fifth_wrong_one_is_429_login_locked() -> None:
    make_seller()
    answers = wrong(5)
    assert [answer["statusCode"] for answer in answers] == [401, 401, 401, 401, 429]
    locked = answers[4]
    assert error_code(locked) == "login_locked"
    assert_matches_schema("api_error_response", json_body(locked))
    assert json_body(locked)["error"]["details"] == {"retry_after_s": LOCK_S}
    assert json_body(locked)["error"]["message_vi"]
    assert "cookies" not in locked


def test_while_locked_even_the_right_password_gets_429(fake_clock: FakeClock) -> None:
    make_seller()
    wrong(5)
    for waited in (0, 1, 299, 300):
        fake_clock.advance(waited)
        answer = login(PHONE, PASSWORD)
        assert answer["statusCode"] == 429
        assert error_code(answer) == "login_locked"
        assert "cookies" not in answer


def test_retry_after_s_counts_down_to_the_end_of_the_lock(fake_clock: FakeClock) -> None:
    make_seller()
    wrong(5)
    left = []
    for step in (0, 100, 500, 299):
        fake_clock.advance(step)
        left.append(json_body(login())["error"]["details"]["retry_after_s"])
    assert left == [900, 800, 300, 1]


def test_the_lock_is_over_after_15_minutes_and_the_right_password_logs_in(fake_clock: FakeClock) -> None:
    make_seller()
    wrong(5)
    fake_clock.advance(LOCK_S - 1)
    assert login()["statusCode"] == 429
    fake_clock.advance(1)  # exactly 15 minutes after the 5th wrong password
    response = login()
    assert response["statusCode"] == 200
    assert cookie_value(response)


def test_after_the_lock_a_new_count_starts(session_key: bytes, fake_clock: FakeClock) -> None:
    make_seller()
    wrong(5)
    fake_clock.advance(LOCK_S)
    assert [answer["statusCode"] for answer in wrong(4)] == [401, 401, 401, 401]
    assert wrong(1)[0]["statusCode"] == 429


def test_the_wrong_password_after_the_lock_is_a_plain_401_again(session_key: bytes, fake_clock: FakeClock) -> None:
    make_seller()
    wrong(5)
    fake_clock.advance(LOCK_S)
    answer = login(PHONE, "sai-mat-khau")
    assert answer["statusCode"] == 401
    stored = counter(session_key)
    assert stored is not None and stored["count"] == 1


def test_a_right_password_on_the_fifth_try_logs_in() -> None:
    """The lock is for 5 WRONG passwords: the 5th attempt may still be the right one."""
    make_seller()
    assert [answer["statusCode"] for answer in wrong(4)] == [401] * 4
    assert login()["statusCode"] == 200


def test_a_right_login_clears_the_counter(session_key: bytes) -> None:
    make_seller()
    wrong(3)
    assert counter(session_key) is not None
    assert login()["statusCode"] == 200
    assert counter(session_key) is None
    # The slate is clean: 4 more wrong passwords are still not enough to lock.
    assert [answer["statusCode"] for answer in wrong(4)] == [401] * 4


def test_the_lock_follows_the_phone_not_the_ip(session_key: bytes) -> None:
    make_seller()
    for ip in ("203.0.113.1", "203.0.113.2", "198.51.100.7", "203.0.113.4", "203.0.113.5"):
        event = api_event("POST", "/api/seller/login", body={"phone": PHONE, "password": "sai-mat-khau"}, source_ip=ip)
        handler(event, None)
    assert login(PHONE, PASSWORD)["statusCode"] == 429


def test_each_phone_has_its_own_count(session_key: bytes) -> None:
    make_seller()
    make_seller(phone=OTHER_PHONE, shop_name="Shop khác", password=OTHER_PASSWORD)
    wrong(5, PHONE)
    assert login(PHONE, PASSWORD)["statusCode"] == 429
    assert login(OTHER_PHONE, OTHER_PASSWORD)["statusCode"] == 200  # a lock on one phone is not a lock on all
    assert counter(session_key, OTHER_PHONE) is None


def test_an_unknown_phone_is_locked_in_the_same_way_so_the_lock_does_not_reveal_who_registered() -> None:
    make_seller()
    known = wrong(6, PHONE)
    unknown = wrong(6, UNKNOWN_PHONE)
    assert [a["statusCode"] for a in known] == [a["statusCode"] for a in unknown] == [401, 401, 401, 401, 429, 429]
    assert known[4]["body"] == unknown[4]["body"]
    assert known[5]["body"] == unknown[5]["body"]


def test_a_locked_attempt_costs_no_scrypt(scrypt_calls: list[int]) -> None:
    make_seller()
    wrong(5)
    scrypt_calls.clear()
    assert login()["statusCode"] == 429
    assert scrypt_calls == []


def test_an_invalid_body_is_not_counted_as_a_wrong_password(session_key: bytes) -> None:
    make_seller()
    for body in (
        {"phone": "0912 345 678", "password": PASSWORD},
        {"phone": PHONE, "password": ""},
        {"phone": PHONE, "password": "x" * 73},
        {"phone": PHONE},
        {"phone": PHONE, "password": PASSWORD, "shop_id": "k7m4q2xa"},
    ):
        response = call("POST", "/api/seller/login", body=body)
        assert response["statusCode"] == 400
        assert error_code(response) == "validation_failed"
    assert counter(session_key) is None


# -------------------------------------------------------------------- the counter item (data.md `counters`)


def test_the_counter_item_has_count_locked_until_and_ttl(session_key: bytes, fake_clock: FakeClock) -> None:
    make_seller()
    wrong(2)
    item = counter(session_key)
    assert item is not None
    assert set(item) == {"counter_key", "count", "locked_until", "ttl"}
    assert item["counter_key"] == f"login_fail#{keyed_hash(session_key, PHONE)}"
    assert item["count"] == 2
    assert item["ttl"] == fake_clock.epoch_s + LOCK_S  # 15 minutes after the last wrong password
    assert isinstance(item["ttl"], int) and isinstance(item["locked_until"], int)


def test_the_fifth_wrong_password_sets_locked_until_15_minutes_ahead(session_key: bytes, fake_clock: FakeClock) -> None:
    make_seller()
    wrong(5)
    item = counter(session_key)
    assert item is not None
    assert item["count"] == 5
    assert item["locked_until"] == fake_clock.epoch_s + LOCK_S
    assert item["ttl"] >= item["locked_until"]


def test_the_ttl_moves_with_the_last_wrong_password(session_key: bytes, fake_clock: FakeClock) -> None:
    make_seller()
    wrong(1)
    first = counter(session_key)
    fake_clock.advance(300)
    wrong(1)
    second = counter(session_key)
    assert first is not None and second is not None
    assert second["ttl"] - first["ttl"] == 300
    assert second["count"] == 2


def test_the_counter_key_holds_a_keyed_hash_never_the_phone(session_key: bytes) -> None:
    make_seller()
    wrong(1)
    keys: list[Any] = [item["counter_key"] for item in db.table("counters").scan()["Items"]]
    assert keys == [f"login_fail#{keyed_hash(session_key, PHONE)}"]
    assert PHONE not in keys[0]
    assert len(keys[0]) == len("login_fail#") + 32


def test_the_count_is_added_atomically(monkeypatch: pytest.MonkeyPatch) -> None:
    """`ADD` on the server, not read-then-write in the app (two wrong passwords at once must both count)."""
    make_seller()
    expressions: list[str] = []
    client = db.dynamodb_client()
    real = client.update_item

    def spy(**kwargs: Any) -> Any:
        expressions.append(kwargs["UpdateExpression"])
        return real(**kwargs)

    monkeypatch.setattr(client, "update_item", spy)
    wrong(2)
    assert any(" ADD " in f" {expression} " or expression.startswith("ADD ") for expression in expressions)
    assert not any("count + " in expression or "#c + " in expression for expression in expressions)


def test_a_stale_counter_that_dynamodb_has_not_deleted_yet_is_ignored(
    session_key: bytes, fake_clock: FakeClock
) -> None:
    """DynamoDB may keep an expired item for up to 48 hours (data.md section 1): the code compares the time itself."""
    make_seller()
    stale = fake_clock.epoch_s - 3600
    key = f"login_fail#{keyed_hash(session_key, PHONE)}"
    db.table("counters").put_item(Item={"counter_key": key, "count": 4, "locked_until": stale, "ttl": stale})
    answer = login(PHONE, "sai-mat-khau")
    assert answer["statusCode"] == 401  # not the 5th: yesterday's wrong passwords are forgotten
    item = counter(session_key)
    assert item is not None and item["count"] == 1
    assert item["ttl"] == fake_clock.epoch_s + LOCK_S


def test_an_expired_lock_that_is_still_in_the_table_does_not_lock(session_key: bytes, fake_clock: FakeClock) -> None:
    make_seller()
    gone = fake_clock.epoch_s - 1
    key = f"login_fail#{keyed_hash(session_key, PHONE)}"
    db.table("counters").put_item(Item={"counter_key": key, "count": 5, "locked_until": gone, "ttl": gone})
    assert login()["statusCode"] == 200
    assert counter(session_key) is None


def test_a_login_for_an_unknown_phone_writes_a_counter_for_it_too(session_key: bytes) -> None:
    wrong(1, UNKNOWN_PHONE)
    item = counter(session_key, UNKNOWN_PHONE)
    assert item is not None and item["count"] == 1


# ------------------------------------------------------ attempts that overlap cannot get past the limit


def test_attempts_that_overlap_never_check_more_than_five_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    """The attempt is counted BEFORE the password is checked, so ten requests that arrive while the first is still
    being checked (scrypt takes ~100 ms) cannot all try a password: only five are ever checked."""
    make_seller()
    real = crypto.verify_password
    checked: list[str] = []
    nested: list[dict[str, Any]] = []

    def verify(password: str, stored: str) -> bool:
        checked.append(password)
        if len(checked) == 1:  # while attempt 1 is being checked, nine more arrive
            nested.extend(login(PHONE, f"guess-number-{n:02d}") for n in range(9))
        return real(password, stored)

    monkeypatch.setattr(crypto, "verify_password", verify)
    outer = login(PHONE, "guess-number-00")
    assert len(checked) == 5
    assert outer["statusCode"] == 401  # it was attempt number 1
    assert [answer["statusCode"] for answer in nested] == [401, 401, 401, 429, 429, 429, 429, 429, 429]


# ---------------------------------------------------------------------------------- data that is not as expected


def test_an_account_whose_shop_is_missing_is_a_500_not_a_login() -> None:
    make_seller()
    shop = db.table("shops").scan()["Items"][0]
    db.table("shops").delete_item(Key={"shop_id": shop["shop_id"]})
    answer = login()
    assert answer["statusCode"] == 500
    assert error_code(answer) == "internal_error"
    assert "cookies" not in answer
    assert PHONE not in answer["body"]


# --------------------------------------------------------------------------------------- broken account row


def test_an_account_row_with_no_email_makes_login_a_500_and_not_a_profile_without_one() -> None:
    """data.md: every `accounts` row has `email`, and `SellerProfile.email` is required. A row without it (none exists
    outside tests) fails closed with 500, in login as in `me`; such rows are backfilled, the code has no fallback."""
    make_seller()
    db.table("accounts").update_item(Key={"phone": PHONE}, UpdateExpression="REMOVE email")
    response = login()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert "set-cookie" not in {name.lower() for name in response.get("headers", {})}
    assert not response.get("cookies")
    assert PHONE not in response["body"]
