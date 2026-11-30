"""Log lines and error bodies of the account endpoints hold no password, phone number, email address, signing key or
cookie value (AGENTS.md rules 9 and 10), and without the signing key every account endpoint fails closed with
500 internal_error."""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError

from app import accounts, crypto, db, signing_key
from tests.conftest import TEST_SESSION_KEY, TEST_SESSION_KEY_BYTES
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.seller_helpers import (
    EMAIL,
    FULL_NAME,
    OTHER_EMAIL,
    OTHER_PASSWORD,
    PASSWORD,
    PHONE,
    SHOP_NAME,
    call,
    cookie_value,
    craft_cookie,
    login,
    logout,
    me,
    register,
    shop_link,
)

BAD_EMAIL = "Not.Valid@Example.COM"  # an address the API refuses (upper case); it must not come back in the error
SPACED_EMAIL = "  spaced.out@example.net \n"  # one the API accepts after trimming

SECRETS = (
    PASSWORD,
    OTHER_PASSWORD,
    PHONE,
    EMAIL,
    OTHER_EMAIL,
    BAD_EMAIL,
    BAD_EMAIL.lower(),
    SPACED_EMAIL.strip(),
    TEST_SESSION_KEY,
    TEST_SESSION_KEY_BYTES.hex(),
    "sai-mat-khau",
    "scrypt$",
)


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def collect(caplog: pytest.LogCaptureFixture) -> str:
    return caplog.text + "\n".join(json.dumps(record.__dict__, default=str) for record in caplog.records)


# ------------------------------------------------------------------------- what the happy paths and errors log


@pytest.mark.usefixtures("tables", "session_key", "fake_clock")
def test_no_flow_logs_anything_private(caplog: pytest.LogCaptureFixture, fake_clock: FakeClock) -> None:
    with caplog.at_level(logging.DEBUG, logger="app"), caplog.at_level(logging.WARNING):
        first = register()
        cookie = cookie_value(first)
        register(password=OTHER_PASSWORD, email=OTHER_EMAIL)  # phone_taken
        register(email=BAD_EMAIL)  # 400
        register(phone="0900000002", email=SPACED_EMAIL, shop_name="Shop khác")  # 201, the email trimmed
        login()
        for _ in range(5):
            login(PHONE, "sai-mat-khau")  # up to the lock
        login()  # locked
        fake_clock.advance(901)
        login()
        me(cookie)
        me("garbage")
        shop_link(cookie)
        logout(cookie)
        call("POST", "/api/seller/register", body={"phone": PHONE, "password": "x"})  # 400
    text = collect(caplog)
    for private in (*SECRETS, cookie, FULL_NAME, SHOP_NAME):
        assert private not in text, private


@pytest.mark.usefixtures("tables", "session_key", "fake_clock")
def test_no_error_body_holds_anything_private() -> None:
    register()
    cookie = cookie_value(login())
    bodies = [
        register(password=OTHER_PASSWORD, email=OTHER_EMAIL),  # 409
        register(email=BAD_EMAIL),  # 400
        register(email="   "),  # 400
        call("POST", "/api/seller/register", body={"phone": PHONE, "password": "x", "email": BAD_EMAIL}),  # 400
        login(PHONE, "sai-mat-khau"),  # 401
        call("POST", "/api/seller/login", body={"phone": PHONE, "password": ""}),  # 400
        me(None),  # 401
        me("garbage"),  # 401
        *[login(PHONE, "sai-mat-khau") for _ in range(4)],  # the last one is the 429
    ]
    for response in bodies:
        assert response["statusCode"] >= 400
        assert_matches_schema("api_error_response", json_body(response))
        for private in (*SECRETS, cookie, FULL_NAME):
            assert private not in response["body"], private


@pytest.mark.usefixtures("tables", "session_key", "fake_clock")
def test_an_unexpected_error_in_a_route_leaks_nothing(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    register()

    def explode(phone: str) -> Any:
        raise RuntimeError(
            f"cannot read account {phone} of {EMAIL} with password {PASSWORD} and key {TEST_SESSION_KEY}"
        )

    monkeypatch.setattr(accounts, "find_account", explode)
    with caplog.at_level(logging.DEBUG, logger="app"), caplog.at_level(logging.WARNING):
        response = login()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert_matches_schema("api_error_response", json_body(response))
    text = collect(caplog)
    for private in (PHONE, EMAIL, PASSWORD, TEST_SESSION_KEY, "cannot read account"):
        assert private not in response["body"] and private not in text
    assert "RuntimeError" in text  # what failed is logged; what it said is not


@pytest.mark.usefixtures("tables", "session_key", "fake_clock")
def test_a_dynamodb_failure_logs_the_aws_code_and_nothing_private(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise ClientError(
            {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": f"{PHONE}"}}, "GetItem"
        )

    monkeypatch.setattr(db, "get_item", broken)
    with caplog.at_level(logging.DEBUG, logger="app"), caplog.at_level(logging.WARNING):
        response = login()
    assert response["statusCode"] == 500
    text = collect(caplog)
    assert "ProvisionedThroughputExceededException" in text
    assert PHONE not in text and PASSWORD not in text


# ------------------------------------------------------------------------- no signing key: fail closed


@pytest.mark.usefixtures("tables", "aws")
@pytest.mark.parametrize(
    "send",
    [
        lambda: register(),
        lambda: login(),
        lambda: me(craft_cookie({"v": 1, "typ": "seller", "shop_id": "k7m4q2xa", "exp": 4_000_000_000}, b"guess" * 8)),
        lambda: logout(craft_cookie({"v": 1, "typ": "seller", "shop_id": "k7m4q2xa", "exp": 4_000_000_000}, b"x" * 40)),
    ],
    ids=["register", "login", "me-with-a-cookie", "logout-with-a-cookie"],
)
def test_without_the_signing_key_every_account_endpoint_is_500_internal_error(send: Any) -> None:
    response = send()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert_matches_schema("api_error_response", json_body(response))
    assert "cookies" not in response  # nothing was signed


@pytest.mark.usefixtures("tables", "aws")
def test_register_without_the_signing_key_creates_nothing() -> None:
    assert register()["statusCode"] == 500
    assert db.table("accounts").scan()["Items"] == []
    assert db.table("shops").scan()["Items"] == []


@pytest.mark.usefixtures("tables", "aws")
def test_login_without_the_signing_key_counts_nothing_and_checks_no_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked: list[str] = []

    def verify(password: str, _stored: str) -> bool:
        checked.append(password)
        return False

    monkeypatch.setattr(crypto, "verify_password", verify)
    assert login()["statusCode"] == 500
    assert checked == []
    assert db.table("counters").scan()["Items"] == []


@pytest.mark.usefixtures("tables", "aws")
def test_a_missing_cookie_is_401_even_without_the_key() -> None:
    """There is nothing to check, so the key is not needed to say no."""
    for answer in (me(None), shop_link(None), logout(None)):
        assert answer["statusCode"] == 401
        assert "cookies" not in answer


@pytest.mark.usefixtures("tables", "aws")
def test_the_failure_is_logged_with_its_cause_and_no_secret(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        register()
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == "app.main"]
    assert len(records) == 1
    assert records[0]["event"] == "unhandled_error"
    assert records[0]["exc_type"] == "SigningKeyError"
    assert "ParameterNotFound" in records[0]["detail"]
    text = collect(caplog)
    assert PHONE not in text and PASSWORD not in text and FULL_NAME not in text


@pytest.mark.usefixtures("tables", "aws")
def test_a_key_in_ssm_that_is_not_32_bytes_of_base64_is_a_500_and_nothing_is_signed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Blank, a passphrase, base64 of 16 or 33 bytes: each one fails closed. Nothing is signed, nothing is written,
    and the value does not reach the log."""
    ssm = boto3.client("ssm", region_name="ap-southeast-2")
    bad = ["   ", "too-short", "a passphrase that is long enough to look like a key", b64(bytes(16)), b64(bytes(33))]
    with caplog.at_level(logging.DEBUG, logger="app"), caplog.at_level(logging.WARNING):
        for value in bad:
            signing_key.reset_cache()
            ssm.put_parameter(
                Name="/thatkhong/local/session-signing-key", Value=value, Type="SecureString", Overwrite=True
            )
            for response in (register(), login(), me(craft_cookie({"v": 1}, b"x" * 32))):
                assert response["statusCode"] == 500
                assert error_code(response) == "internal_error"
                assert "cookies" not in response
                assert value.strip() not in response["body"] or not value.strip()  # a blank value is nothing to find
    assert db.table("accounts").scan()["Items"] == []
    assert db.table("counters").scan()["Items"] == []
    text = collect(caplog)
    for value in (v.strip() for v in bad if v.strip()):
        assert value not in text
    assert "SigningKeyError" in text


@pytest.mark.usefixtures("tables", "aws")
def test_access_denied_on_the_parameter_is_a_500(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Denied:
        def get_parameter(self, **_kwargs: Any) -> Any:
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "not allowed"}}, "GetParameter")

    real: Any = boto3.client
    monkeypatch.setattr(
        boto3, "client", lambda service, *a, **k: Denied() if service == "ssm" else real(service, *a, **k)
    )
    with caplog.at_level(logging.WARNING):
        response = login()
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert "AccessDeniedException" in caplog.text
    assert "not allowed" not in caplog.text


@pytest.mark.usefixtures("tables", "session_key")
def test_a_key_that_appears_later_is_picked_up_after_a_failed_read() -> None:
    """A failed read is not remembered: the next request tries SSM again."""
    ssm = boto3.client("ssm", region_name="ap-southeast-2")
    ssm.delete_parameter(Name="/thatkhong/local/session-signing-key")
    assert register()["statusCode"] == 500
    ssm.put_parameter(Name="/thatkhong/local/session-signing-key", Value=TEST_SESSION_KEY, Type="SecureString")
    assert register()["statusCode"] == 201


@pytest.mark.usefixtures("tables", "session_key")
def test_the_key_is_used_from_memory_after_the_first_request(monkeypatch: pytest.MonkeyPatch) -> None:
    assert register()["statusCode"] == 201
    reads: list[int] = []
    real: Any = boto3.client

    def counting(service: str, *args: Any, **kwargs: Any) -> Any:
        reads.append(1)
        return real(service, *args, **kwargs)

    monkeypatch.setattr(boto3, "client", counting)
    for _ in range(3):
        assert login()["statusCode"] == 200
    assert signing_key.get_signing_key() == TEST_SESSION_KEY_BYTES
    assert reads == []  # no further SSM client was even built
