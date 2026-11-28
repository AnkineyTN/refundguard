"""GET /api/buyer/shops/{shop_id} (api.md endpoint 18): public shop name from the `shops` table, via moto."""

from __future__ import annotations

from typing import Any

import boto3
import pytest

from app import db
from app.main import handler
from app.tables import create_tables
from tests.contract_schema import assert_matches_schema
from tests.events import api_event, error_code, json_body

SHOP_ID = "k7m4q2xa"
OWNER_PHONE = "0912345678"


def get_shop(shop_id: str) -> dict[str, Any]:
    return handler(api_event("GET", f"/api/buyer/shops/{shop_id}"), None)


def put_shop(shop_id: str = SHOP_ID, shop_name: str = "Gốm Lan Bát Tràng") -> None:
    db.table("shops").put_item(
        Item={
            "shop_id": shop_id,
            "shop_name": shop_name,
            "owner_phone": OWNER_PHONE,
            "is_demo": False,
            "created_at": "2026-11-29T08:00:00.000Z",
        }
    )


@pytest.mark.usefixtures("tables")
def test_existing_shop_is_200_and_matches_the_contract() -> None:
    put_shop()
    response = get_shop(SHOP_ID)
    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/json; charset=utf-8"
    assert json_body(response) == {"shop_id": SHOP_ID, "shop_name": "Gốm Lan Bát Tràng"}
    assert_matches_schema("shop_public", json_body(response))
    assert "Gốm Lan Bát Tràng" in response["body"]  # UTF-8 on the wire, not \u escapes


@pytest.mark.usefixtures("tables")
def test_the_public_page_never_shows_the_owner() -> None:
    put_shop()
    response = get_shop(SHOP_ID)
    assert set(json_body(response)) == {"shop_id", "shop_name"}
    assert OWNER_PHONE not in response["body"]
    assert "created_at" not in response["body"] and "is_demo" not in response["body"]


@pytest.mark.usefixtures("tables")
def test_the_route_reads_only_the_public_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Data minimization: the owner's phone is never even loaded for a buyer-facing page."""
    put_shop()
    asked: list[Any] = []
    real_get_item = db.get_item

    def spy(name: Any, key: Any, **kwargs: Any) -> Any:
        asked.append((name, dict(key), kwargs.get("attributes")))
        return real_get_item(name, key, **kwargs)

    monkeypatch.setattr(db, "get_item", spy)
    assert get_shop(SHOP_ID)["statusCode"] == 200
    assert asked == [("shops", {"shop_id": SHOP_ID}, ["shop_id", "shop_name"])]


@pytest.mark.usefixtures("tables")
def test_only_the_requested_shop_is_returned() -> None:
    put_shop("k7m4q2xa", "Shop A")
    put_shop("p3r9t5vw", "Shop B")
    assert json_body(get_shop("p3r9t5vw")) == {"shop_id": "p3r9t5vw", "shop_name": "Shop B"}
    assert json_body(get_shop("k7m4q2xa")) == {"shop_id": "k7m4q2xa", "shop_name": "Shop A"}


@pytest.mark.usefixtures("tables")
def test_unknown_shop_is_404_shop_not_found() -> None:
    put_shop()
    response = get_shop("p3r9t5vw")  # well-formed, but nobody has it
    assert response["statusCode"] == 404
    assert error_code(response) == "shop_not_found"
    assert_matches_schema("api_error_response", json_body(response))
    assert json_body(response)["error"]["message_vi"]


@pytest.mark.usefixtures("tables")
def test_tables_of_another_prefix_are_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    """A local or dev run (another TABLE_PREFIX) never sees the shops of a different stage."""
    put_shop()
    assert get_shop(SHOP_ID)["statusCode"] == 200
    monkeypatch.setenv("TABLE_PREFIX", "tk-other-")
    create_tables(db.dynamodb_client(), "tk-other-")
    other = get_shop(SHOP_ID)
    assert other["statusCode"] == 404
    assert error_code(other) == "shop_not_found"
    monkeypatch.setenv("TABLE_PREFIX", "tk-test-")
    assert get_shop(SHOP_ID)["statusCode"] == 200


@pytest.mark.parametrize(
    "shop_id",
    [
        "K7M4Q2XA",  # upper case
        "k7m4q2x",  # 7 characters
        "k7m4q2xaa",  # 9 characters
        "k7m4q2x0",  # 0 is not in the alphabet
        "k7m4q2x1",  # nor 1
        "k7m4q2xi",  # nor i
        "k7m4q2xl",  # nor l
        "k7m4q2xo",  # nor o
        "k7m4q2x-",
        "k7m4q2x%20",
        "k7m4q2xa%0A",  # a trailing newline must not slip past the pattern
        "k7m4q2xa%00",
        "%E2%82%AC" * 3,
        "..%2F..%2Fx",
        "' OR 1=1",
    ],
)
def test_malformed_shop_id_is_404_without_touching_dynamodb(shop_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    touched: list[str] = []

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        touched.append("aws client or resource was built")
        raise AssertionError("DynamoDB must not be reached for a malformed shop_id")

    monkeypatch.setattr(boto3, "client", forbidden)
    monkeypatch.setattr(boto3, "resource", forbidden)
    monkeypatch.setattr(db, "table", forbidden)
    monkeypatch.setattr(db, "dynamodb_resource", forbidden)
    monkeypatch.setattr(db, "dynamodb_client", forbidden)

    response = get_shop(shop_id)
    assert touched == []
    assert response["statusCode"] == 404
    assert error_code(response) == "shop_not_found"
    assert_matches_schema("api_error_response", json_body(response))


def test_missing_shop_id_segment_is_a_plain_404() -> None:
    for path in ("/api/buyer/shops/", "/api/buyer/shops"):
        response = handler(api_event("GET", path), None)
        assert response["statusCode"] == 404
        assert error_code(response) == "not_found"


@pytest.mark.usefixtures("tables")
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_shop_route_only_answers_get(method: str) -> None:
    put_shop()
    response = handler(api_event(method, f"/api/buyer/shops/{SHOP_ID}", body={}), None)
    assert response["statusCode"] == 404
    assert error_code(response) == "not_found"


@pytest.mark.usefixtures("tables")
def test_a_corrupt_shop_row_is_a_500_not_a_leak() -> None:
    db.table("shops").put_item(Item={"shop_id": SHOP_ID, "shop_name": "", "owner_phone": OWNER_PHONE})
    response = get_shop(SHOP_ID)
    assert response["statusCode"] == 500
    assert error_code(response) == "internal_error"
    assert OWNER_PHONE not in response["body"]
