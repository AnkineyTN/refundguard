"""Bodies that break the contract, and requests with no session, are answered before anything else happens: no
signing key is read, no password is hashed, no table is touched. The fixtures here forbid every AWS call, so each
test proves that as well as the status code."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import boto3
import pytest

from app import db
from app.main import handler
from app.schemas.generated import SellerLoginRequest, SellerRegisterRequest
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body
from tests.seller_helpers import EMAIL, PASSWORD, PHONE, call, logout, me, register_body, shop_link


@pytest.fixture(autouse=True)
def _no_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("a request that is refused up front must not reach AWS or hash a password")

    monkeypatch.setattr(boto3, "client", refuse)
    monkeypatch.setattr(boto3, "resource", refuse)
    monkeypatch.setattr(db, "dynamodb_client", refuse)
    monkeypatch.setattr(db, "dynamodb_resource", refuse)
    monkeypatch.setattr(db, "table", refuse)
    monkeypatch.setattr(hashlib, "scrypt", refuse)


def fields_of(response: dict[str, Any]) -> set[str]:
    return {item["field"] for item in json_body(response)["error"]["details"]["fields"]}


def assert_validation_failed(response: dict[str, Any]) -> None:
    assert response["statusCode"] == 400
    assert error_code(response) == "validation_failed"
    assert_matches_schema("api_error_response", json_body(response))
    assert "cookies" not in response


# ------------------------------------------------------------------------------------------------ register


@pytest.mark.parametrize(
    ("changes", "bad_field"),
    [
        ({"phone": "+84912345678"}, "phone"),
        ({"phone": "912345678"}, "phone"),
        ({"phone": "09123456789"}, "phone"),
        ({"phone": "0912 345 678"}, "phone"),
        ({"phone": "1912345678"}, "phone"),
        ({"phone": 912345678}, "phone"),
        ({"phone": None}, "phone"),
        ({"password": "1234567"}, "password"),  # 7 characters
        ({"password": "x" * 73}, "password"),
        ({"password": 12345678}, "password"),
        ({"full_name": ""}, "full_name"),
        ({"full_name": "N" * 101}, "full_name"),
        ({"shop_name": ""}, "shop_name"),
        ({"shop_name": "S" * 81}, "shop_name"),
        ({"shop_name": ["a"]}, "shop_name"),
        # The email must match common.schema.json#/$defs/email: lower case, one @, a dot in the domain, 6 to 254.
        ({"email": "Shop.Gomsu@example.com"}, "email"),  # upper case: the server does not lowercase it for you
        ({"email": "SHOP.GOMSU@EXAMPLE.COM"}, "email"),
        ({"email": "shop.gomsu@Example.com"}, "email"),
        ({"email": "shop.gomsu.example.com"}, "email"),  # no @
        ({"email": "shop@gomsu@example.com"}, "email"),  # two @
        ({"email": "shop.gomsu@example"}, "email"),  # no dot in the domain
        ({"email": "@example.com"}, "email"),
        ({"email": "shop@.com"}, "email"),
        ({"email": "shop@example..com"}, "email"),
        ({"email": "shop gomsu@example.com"}, "email"),  # a space inside
        ({"email": "shop.gomsu@example.com extra"}, "email"),
        ({"email": "shop,gomsu@example.com"}, "email"),
        ({"email": "shop.gomsu@example.com\nbcc:x@y.com"}, "email"),  # a line break inside (header injection)
        ({"email": "shop <shop.gomsu@example.com>"}, "email"),
        ({"email": "shôp@example.com"}, "email"),  # not ASCII
        ({"email": "a@b.c"}, "email"),  # 5 characters: the contract asks for at least 6
        ({"email": "a" * 250 + "@b.co"}, "email"),  # 255 characters: the contract allows at most 254
        ({"email": ""}, "email"),
        ({"email": "   "}, "email"),
        ({"email": " shop.gomsu@example.com"}, "email"),  # the API does not trim the email: the web does
        ({"email": 12345678}, "email"),
        ({"email": None}, "email"),
        ({"email": ["shop.gomsu@example.com"]}, "email"),
    ],
)
def test_a_register_body_that_breaks_the_schema_is_400(changes: dict[str, Any], bad_field: str) -> None:
    response = call("POST", "/api/seller/register", body=register_body(**changes))
    assert_validation_failed(response)
    assert bad_field in fields_of(response)


@pytest.mark.parametrize("missing", ["full_name", "phone", "email", "shop_name", "password"])
def test_a_missing_register_field_is_400(missing: str) -> None:
    body = register_body()
    del body[missing]
    response = call("POST", "/api/seller/register", body=body)
    assert_validation_failed(response)
    assert missing in fields_of(response)


@pytest.mark.parametrize("extra", ["shop_id", "is_demo", "role", "owner_phone"])
def test_an_unknown_register_field_is_refused_so_the_shop_is_never_taken_from_the_body(extra: str) -> None:
    """A seller cannot choose the shop id (or make a shop a demo shop): the contract has no such field."""
    response = call("POST", "/api/seller/register", body={**register_body(), extra: "k7m4q2xa"})
    assert_validation_failed(response)
    assert extra in fields_of(response)


@pytest.mark.parametrize("value", ["   ", "\t\n", "  "])
@pytest.mark.parametrize("field", ["shop_name", "full_name"])
def test_a_name_of_only_spaces_is_400(field: str, value: str) -> None:
    """The schema accepts it; on the buyer's page it would be a shop with a blank name."""
    response = call("POST", "/api/seller/register", body=register_body(**{field: value}))
    assert_validation_failed(response)
    assert field in fields_of(response)


def test_both_blank_names_are_reported_together() -> None:
    response = call("POST", "/api/seller/register", body=register_body(shop_name=" ", full_name=" "))
    assert_validation_failed(response)
    assert fields_of(response) == {"shop_name", "full_name"}


def test_a_register_body_without_the_json_content_type_is_400() -> None:
    response = call("POST", "/api/seller/register", body=json.dumps(register_body()))  # a str body: no content-type
    assert_validation_failed(response)


@pytest.mark.parametrize("raw", ["", "not json", "[]", "null", '{"phone": ', "\ud800"])
def test_a_register_body_that_is_not_a_json_object_is_400(raw: str) -> None:
    event = api_event("POST", "/api/seller/register", body=raw, headers={"content-type": "application/json"})
    assert_validation_failed(handler(event, None))


def test_the_validation_answer_never_repeats_what_was_typed() -> None:
    body = register_body(phone="0912-SECRET", password="short", email="Secret.Mail@Example.com")
    response = call("POST", "/api/seller/register", body=body)
    assert_validation_failed(response)
    assert fields_of(response) == {"phone", "password", "email"}
    for private in ("0912-SECRET", "short", "Secret.Mail", "secret.mail", "example.com"):
        assert private not in response["body"]


def test_the_request_models_have_no_shop_id() -> None:
    assert "shop_id" not in SellerRegisterRequest.model_fields
    assert "shop_id" not in SellerLoginRequest.model_fields


# --------------------------------------------------------------------------------------------------- login


@pytest.mark.parametrize(
    "body",
    [
        {"phone": "0912 345 678", "password": PASSWORD},
        {"phone": "+84912345678", "password": PASSWORD},
        {"phone": PHONE, "password": ""},
        {"phone": PHONE, "password": "x" * 73},
        {"phone": PHONE},
        {"password": PASSWORD},
        {"phone": 912345678, "password": PASSWORD},
        {"phone": PHONE, "password": PASSWORD, "shop_id": "k7m4q2xa"},
        {"phone": PHONE, "password": None},
        {},
        # The email is contact information, not a login name: login stays phone and password.
        {"email": EMAIL, "password": PASSWORD},
        {"phone": EMAIL, "password": PASSWORD},
        {"phone": PHONE, "password": PASSWORD, "email": EMAIL},
    ],
)
def test_a_login_body_that_breaks_the_schema_is_400(body: dict[str, Any]) -> None:
    assert_validation_failed(call("POST", "/api/seller/login", body=body))


def test_a_login_body_without_the_json_content_type_is_400() -> None:
    response = call("POST", "/api/seller/login", body='{"phone": "0912345678", "password": "x"}')
    assert_validation_failed(response)


# ------------------------------------------------------------------------------------------- no session


def test_without_a_cookie_the_protected_routes_say_401_without_asking_for_the_key() -> None:
    """`me`, `shop-link` and `logout` (api.md section 5: every seller endpoint but register and login)."""
    for answer in (me(None), shop_link(None), logout(None)):
        assert answer["statusCode"] == 401
        assert error_code(answer) == "unauthenticated"
        assert_matches_schema("api_error_response", json_body(answer))
        assert "cookies" not in answer  # a refused logout deletes nothing
