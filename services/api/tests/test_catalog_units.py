"""Small pieces under the product and order endpoints: ULIDs, order codes, `query_by_shop` and `batch_get`."""

from __future__ import annotations

import re

import pytest

from app import db, ids

SHOP = "k7m4q2xa"


def test_a_ulid_is_26_crockford_characters_and_sorts_by_time() -> None:
    first, second = ids.new_ulid(1_700_000_000_000), ids.new_ulid(1_700_000_000_001)
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", first)
    assert ids.is_ulid(first) and ids.is_ulid(second)
    assert first < second


def test_a_ulid_carries_its_time_in_the_first_ten_characters() -> None:
    assert ids.new_ulid(0)[:10] == "0000000000"
    assert ids.new_ulid(1)[:10] == "0000000001"
    assert ids.new_ulid((1 << 48) - 1)[:10] == "7ZZZZZZZZZ"
    with pytest.raises(ValueError, match="48 bits"):
        ids.new_ulid(1 << 48)


def test_ulids_made_in_one_millisecond_differ() -> None:
    assert len({ids.new_ulid(5) for _ in range(200)}) == 200


@pytest.mark.parametrize(
    "value", ["", "01KB2Y3J6Q8W4N5T7V9XAC0DE", "01KB2Y3J6Q8W4N5T7V9XAC0DEFG", "01kb2y3j6q8w4n5t7v9xac0def", "I" * 26]
)
def test_is_ulid_refuses_other_shapes(value: str) -> None:
    assert not ids.is_ulid(value)


def test_a_suggested_order_code_is_dh_and_six_unambiguous_characters() -> None:
    for _ in range(200):
        code = ids.new_order_code()
        assert re.fullmatch(r"DH-[A-HJKMNP-Z2-9]{6}", code)
        assert ids.is_order_code(code)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("DH-7K2Q9M", True),
        ("AB1", True),
        ("A" * 32, True),
        ("AB", False),
        ("A" * 33, False),
        ("-AB", False),
        ("dh-1", False),
        ("A B", False),
    ],
)
def test_is_order_code(value: str, expected: bool) -> None:
    assert ids.is_order_code(value) is expected


@pytest.mark.usefixtures("tables")
def test_query_by_shop_reads_only_that_shop_and_can_go_newest_first() -> None:
    for shop in (SHOP, "p3r9t5vw"):
        for number in range(3):
            db.table("products").put_item(
                Item={"shop_id": shop, "product_id": f"P{number}", "name": f"{shop}-{number}"}
            )
    forward = db.query_by_shop("products", SHOP)
    backward = db.query_by_shop("products", SHOP, newest_first=True)
    assert [row["product_id"] for row in forward] == ["P0", "P1", "P2"]
    assert [row["product_id"] for row in backward] == ["P2", "P1", "P0"]
    assert {row["shop_id"] for row in forward + backward} == {SHOP}
    assert [row["product_id"] for row in db.query_by_shop("products", SHOP, newest_first=True, limit=2)] == ["P2", "P1"]
    assert db.query_by_shop("products", SHOP, attributes=["name"]) == [{"name": f"{SHOP}-{n}"} for n in range(3)]


@pytest.mark.usefixtures("tables")
def test_batch_get_returns_existing_items_once_and_in_chunks_of_100() -> None:
    for number in range(130):
        db.table("products").put_item(Item={"shop_id": SHOP, "product_id": f"P{number:03d}", "price_vnd": number})
    keys = [{"shop_id": SHOP, "product_id": f"P{number:03d}"} for number in range(130)]
    keys += [keys[0], {"shop_id": SHOP, "product_id": "missing"}]  # a repeat and a key with no item
    found = db.batch_get("products", keys)
    assert sorted(row["product_id"] for row in found) == [f"P{number:03d}" for number in range(130)]
    assert all(isinstance(row["price_vnd"], int) for row in found)
    assert db.batch_get("products", []) == []
