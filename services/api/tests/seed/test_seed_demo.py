"""The seed script of C5 (infra/seed): trial accounts, sample products, orders and requests, all in moto."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import TEST_SESSION_KEY
from tests.events import error_code, json_body
from tests.seed import helpers
from tests.seed.helpers import PASSWORD, PHONES, cookie_of, get_json, run_seed, scan, shop_of, table_sizes
from tests.seller_helpers import call, login

ORDERS_PER_SHOP = 20


# ---------------------------------------------------------------------------------------------- accounts


def test_five_accounts_log_in_and_each_shop_has_3_products_and_20_orders(references: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(references)) == 0
    shops = {shop_of(k) for k in range(1, 6)}
    assert len(shops) == 5
    for k in range(1, 6):
        response = login(PHONES[k - 1], PASSWORD)
        assert response["statusCode"] == 200
        profile = json_body(response)
        assert profile["shop_name"] == f"Shop dùng thử {k}"
        assert profile["email"] == f"trial-{k}@example.com"
        assert profile["shop_url"] == f"https://demo.example.net/s/{shop_of(k)}"
        cookie = cookie_of(k)
        listed = get_json("/api/seller/products", cookie)["items"]
        assert len(listed) == 3
        assert all(item["is_sample"] for item in listed)
        assert len(get_json("/api/seller/orders", cookie)["items"]) == ORDERS_PER_SHOP
        keys = helpers.object_keys(f"references/{shop_of(k)}/")
        assert len(keys) == 3
        assert all(key.endswith(".jpg") for key in keys)


def test_default_is_five_accounts(references: Path) -> None:
    assert run_seed("--references", str(references)) == 0
    assert len(scan("accounts")) == 5


def test_orders_have_one_to_three_different_products_and_some_have_a_quantity(references: Path) -> None:
    assert run_seed("--accounts", "2", "--references", str(references)) == 0
    for k in (1, 2):
        orders = get_json("/api/seller/orders", cookie_of(k))["items"]
        assert len(orders) == ORDERS_PER_SHOP
        assert {len(order["items"]) for order in orders} == {1, 2, 3}
        for order in orders:
            product_ids = [line["product_id"] for line in order["items"]]
            assert len(set(product_ids)) == len(product_ids), order["order_code"]
            assert order["order_code"].startswith("DH-") and not order["is_trial"]
            assert order["has_requests"] is False
            for line in order["items"]:
                assert 1 <= line["quantity"] <= 99
                assert line["line_value_vnd"] == line["price_vnd"] * line["quantity"]
            assert order["order_value_vnd"] == sum(line["line_value_vnd"] for line in order["items"])
        with_quantity = [order for order in orders if any(line["quantity"] >= 2 for line in order["items"])]
        assert len(with_quantity) >= 4


def test_five_wrong_passwords_on_account_1_do_not_lock_account_2(references: Path) -> None:
    assert run_seed("--accounts", "2", "--references", str(references)) == 0
    for _ in range(5):
        login(PHONES[0], "mat-khau-sai-roi")
    assert error_code(login(PHONES[0], PASSWORD)) == "login_locked"
    assert login(PHONES[1], PASSWORD)["statusCode"] == 200


def test_a_shop_does_not_see_the_rows_of_another(references: Path, manifest: Path) -> None:
    assert run_seed("--accounts", "2", "--references", str(references), "--requests", str(manifest)) == 0
    first, second = cookie_of(1), cookie_of(2)
    products_1 = {item["product_id"] for item in get_json("/api/seller/products", first)["items"]}
    products_2 = {item["product_id"] for item in get_json("/api/seller/products", second)["items"]}
    assert products_1 and products_2 and not products_1 & products_2
    orders_1 = {order["order_code"]: order for order in get_json("/api/seller/orders", first)["items"]}
    orders_2 = {order["order_code"]: order for order in get_json("/api/seller/orders", second)["items"]}
    assert {"MAU-01", "MAU-03", "MAU-05"} <= orders_1.keys()
    assert {"MAU-02", "MAU-04"} <= orders_2.keys()
    assert not {"MAU-02", "MAU-04"} & orders_1.keys()
    assert not {"MAU-01", "MAU-03", "MAU-05"} & orders_2.keys()
    requests_of_1 = {ref["request_id"] for order in orders_1.values() for ref in order["active_requests"]}
    requests_of_2 = {ref["request_id"] for order in orders_2.values() for ref in order["active_requests"]}
    assert requests_of_1 and requests_of_2 and not requests_of_1 & requests_of_2


def test_the_trial_order_button_works_on_every_seeded_shop(references: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(references)) == 0
    for k in range(1, 6):
        response = call("POST", "/api/seller/orders/trial", cookie=cookie_of(k))
        assert response["statusCode"] == 201, response["body"]
        order = json_body(response)
        assert order["is_trial"] is True
        assert 1 <= len(order["items"]) <= 2


def test_a_trial_order_does_not_count_as_a_sample_order(references: Path) -> None:
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    assert call("POST", "/api/seller/orders/trial", cookie=cookie_of(1))["statusCode"] == 201
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    assert len(get_json("/api/seller/orders", cookie_of(1))["items"]) == ORDERS_PER_SHOP + 1


# ---------------------------------------------------------------------------------------------- re-running


def test_a_second_run_creates_nothing(references: Path, manifest: Path) -> None:
    args = ("--accounts", "5", "--references", str(references), "--requests", str(manifest))
    assert run_seed(*args) == 0
    before = table_sizes()
    objects = helpers.object_keys()
    assert run_seed(*args) == 0
    assert table_sizes() == before
    assert helpers.object_keys() == objects


def test_the_second_run_reports_zero_records(references: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    assert "accounts=1 products=3 orders=20 requests=0" in capsys.readouterr().out
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    assert "accounts=0 products=0 orders=0 requests=0" in capsys.readouterr().out


def test_a_product_with_the_same_name_is_skipped_and_a_missing_one_is_added(references: Path) -> None:
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    from app import db

    shop_id = shop_of(1)
    rows = db.query_by_shop("products", shop_id)
    gone = next(row for row in rows if row["name"] == "Bình hoa gốm men rạn")
    db.table("products").delete_item(Key={"shop_id": shop_id, "product_id": gone["product_id"]})
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    assert sorted(row["name"] for row in db.query_by_shop("products", shop_id)) == sorted(row["name"] for row in rows)
    assert len(db.query_by_shop("orders", shop_id)) == ORDERS_PER_SHOP


def test_the_trial_shops_are_demo_shops(references: Path) -> None:
    from app import db

    assert run_seed("--accounts", "2", "--references", str(references)) == 0
    for k in (1, 2):
        row = db.get_item("shops", {"shop_id": shop_of(k)})
        assert row is not None and row["is_demo"] is True


def test_a_second_run_puts_the_flags_back_and_adds_no_record(references: Path) -> None:
    from app import db

    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    shop_id = shop_of(1)
    rows = db.query_by_shop("products", shop_id)
    # as if the first run died after create_seller and after create_product, before the flags
    db.table("shops").update_item(
        Key={"shop_id": shop_id},
        UpdateExpression="SET is_demo = :no",
        ExpressionAttributeValues={":no": False},
    )
    for row in rows:
        db.table("products").update_item(
            Key={"shop_id": shop_id, "product_id": row["product_id"]},
            UpdateExpression="SET is_sample = :no",
            ExpressionAttributeValues={":no": False},
        )
    before = table_sizes()
    objects = helpers.object_keys()
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    shop = db.get_item("shops", {"shop_id": shop_id})
    assert shop is not None and shop["is_demo"] is True
    after = db.query_by_shop("products", shop_id)
    assert len(after) == 3 and all(row["is_sample"] is True for row in after)
    assert table_sizes() == before
    assert helpers.object_keys() == objects


# ---------------------------------------------------------------------------------------------- requests


def _requests() -> list[dict[str, Any]]:
    return scan("requests")


def test_sample_requests_are_marked_and_cover_the_three_labels_and_group_c(references: Path, manifest: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) == 0
    rows = _requests()
    assert len(rows) == 5
    assert all(row["is_sample"] is True and row["status"] == "ready" for row in rows)
    item_labels = {item["label"] for row in rows for item in row["items"]}
    assert item_labels == {"trusted", "need_more_evidence", "suspected_fake", "not_photo_verified"}
    groups = {item["classification"]["group"] for row in rows for item in row["items"]}
    assert "not_verifiable" in groups
    by_code = {row["order_code"]: row for row in rows}
    assert by_code["MAU-03"]["label"] == "suspected_fake"
    assert by_code["MAU-03"]["trust_score"] == 35
    assert by_code["MAU-02"]["label"] == "need_more_evidence"
    assert by_code["MAU-05"]["label"] == "not_photo_verified"
    assert by_code["MAU-05"]["trust_score"] is None
    # a (c) line next to a trusted line: the worst label is not_photo_verified; the score is the lowest of the lines
    # that have one (api.md section 5, "Hop yeu cau")
    assert by_code["MAU-04"]["label"] == "not_photo_verified"
    assert by_code["MAU-04"]["trust_score"] == 93


def test_a_sample_request_row_follows_data_md(references: Path, manifest: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) == 0
    row = next(row for row in _requests() if row["order_code"] == "MAU-04")
    shop_id = shop_of(2)
    assert row["shop_id"] == shop_id
    for name in (
        "request_id", "order_code", "buyer_name", "buyer_email", "client_ip_hash", "items", "classification_source",
        "prompt_version", "status", "label", "trust_score", "assess_tier", "cost_estimate_micros", "capture",
        "frames_deleted", "is_sample", "created_at", "updated_at",
    ):  # fmt: skip
        assert name in row, name
    first, second = row["items"]
    assert [first["item_id"], second["item_id"]] == ["i1", "i2"]
    for name in ("product_id", "product_name", "price_vnd", "complaint_text", "classification", "label"):
        assert name in first and name in second
    assert first["verdict"]["request_id"] == row["request_id"]
    assert first["verdict"]["item_id"] == "i1"
    assert "verdict" not in second
    assert second["label"] == "not_photo_verified" and second["trust_score"] is None
    frames = [image["s3_key"] for image in first["verdict"]["evidence_images"] if image["slot"] == "closeup"]
    assert frames == [f"samples/{shop_id}/{row['request_id']}/i1-closeup.jpg"]
    assert set(helpers.object_keys(f"samples/{shop_id}/{row['request_id']}/")) == {
        f"samples/{shop_id}/{row['request_id']}/i1-{slot}.jpg" for slot in ("overview", "closeup", "rotate")
    }
    # the personal data of a sample is a placeholder, and the IP is a hash
    assert row["buyer_email"] == "nguoi-mua-mau@example.com"
    assert len(row["client_ip_hash"]) == 32
    assert row["prompt_version"] == "classify-v2"


def test_the_order_list_shows_the_locked_lines(references: Path, manifest: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) == 0
    orders = {order["order_code"]: order for order in get_json("/api/seller/orders", cookie_of(2))["items"]}
    mixed = orders["MAU-04"]["active_requests"]
    assert [(ref["item_id"], ref["status"], ref["label"]) for ref in mixed] == [
        ("i1", "ready", "trusted"),
        ("i2", "ready", "not_photo_verified"),
    ]
    assert len({ref["request_id"] for ref in mixed}) == 1
    assert [ref["label"] for ref in orders["MAU-02"]["active_requests"]] == ["need_more_evidence"]


def test_sample_requests_copy_the_quantity_and_the_line_value_and_lock_the_order(
    references: Path, manifest: Path
) -> None:
    from app import db

    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) == 0
    by_code = {row["order_code"]: row for row in _requests()}
    for row in by_code.values():
        for item in row["items"]:
            assert item["quantity"] >= 1
            assert item["line_value_vnd"] == item["price_vnd"] * item["quantity"]
    assert [item["quantity"] for item in by_code["MAU-03"]["items"]] == [2]
    assert by_code["MAU-03"]["items"][0]["line_value_vnd"] == 2 * 250_000
    assert [item["quantity"] for item in by_code["MAU-04"]["items"]] == [1, 2]
    assert by_code["MAU-04"]["items"][1]["line_value_vnd"] == 2 * 480_000
    # the lines of the request are the lines of its order
    for code, k in (("MAU-01", 1), ("MAU-02", 2), ("MAU-03", 1), ("MAU-04", 2), ("MAU-05", 1)):
        order = db.get_item("orders", {"shop_id": shop_of(k), "order_code": code})
        assert order is not None and order["has_requests"] is True
        stored = by_code[code]["items"]
        assert [(line["item_id"], line["quantity"], line["line_value_vnd"]) for line in order["items"]] == [
            (item["item_id"], item["quantity"], item["line_value_vnd"]) for item in stored
        ]
    listed = {order["order_code"]: order for order in get_json("/api/seller/orders", cookie_of(1))["items"]}
    assert listed["MAU-03"]["has_requests"] is True
    assert [line["quantity"] for line in listed["MAU-03"]["items"]] == [2]
    assert listed["MAU-03"]["order_value_vnd"] == 500_000
    # sample orders that have no request keep has_requests false
    assert sum(1 for order in listed.values() if not order["has_requests"]) == ORDERS_PER_SHOP


@pytest.mark.xfail(
    reason="app/inbox.py (C2f, not merged on this branch) does not read quantity and line_value_vnd yet", strict=False
)
def test_the_inbox_shows_the_quantity_and_the_line_value_of_a_sample_request(references: Path, manifest: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) == 0
    cookie = cookie_of(2)
    summaries = {entry["order_code"]: entry for entry in get_json("/api/seller/requests", cookie)["items"]}
    summary = summaries["MAU-04"]
    detail = get_json(f"/api/seller/requests/{summary['request_id']}", cookie)
    for view in (summary["items"], detail["items"]):
        assert [(line["quantity"], line["line_value_vnd"]) for line in view] == [(1, 250_000), (2, 960_000)]


def test_the_order_of_a_sample_request_holds_the_lock_of_its_line(references: Path, manifest: Path) -> None:
    from app import db

    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) == 0
    row = db.get_item("orders", {"shop_id": shop_of(1), "order_code": "MAU-01"})
    assert row is not None
    assert set(row["active_requests"]) == {"i1"}


def test_a_line_that_is_already_locked_is_skipped_with_a_warning(
    references: Path, manifest: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from app import db

    manifest.write_text(manifest.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
    # a code the manifest will use, made by the "seller" beforehand and locked by someone else
    from app import orders

    shop_id = shop_of(1)
    row = db.get_item("products", {"shop_id": shop_id, "product_id": _first_product(shop_id)})
    assert row is not None
    orders.create_order(shop_id, "MAU-01", [orders.Line(row["product_id"])])
    db.table("orders").update_item(
        Key={"shop_id": shop_id, "order_code": "MAU-01"},
        UpdateExpression="SET active_requests.#i = :rid",
        ExpressionAttributeNames={"#i": "i1"},
        ExpressionAttributeValues={":rid": "01KB2Y3J6Q8W4N5T7V9XAC0DEF"},
    )
    capsys.readouterr()
    assert run_seed("--accounts", "1", "--references", str(references), "--requests", str(manifest)) == 0
    assert "skipped" in capsys.readouterr().err
    assert scan("requests") == []


def _first_product(shop_id: str) -> str:
    from app import db

    return str(db.query_by_shop("products", shop_id)[0]["product_id"])


# ---------------------------------------------------------------------------------------------- failures


def test_an_empty_references_folder_stops_before_writing_anything(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run_seed("--accounts", "5", "--references", str(empty)) != 0
    assert "reference" in capsys.readouterr().err
    assert all(size == 0 for size in table_sizes().values())
    assert helpers.object_keys() == []


def test_a_missing_references_folder_stops_before_writing_anything(tmp_path: Path) -> None:
    assert run_seed("--accounts", "5", "--references", str(tmp_path / "nope")) != 0
    assert all(size == 0 for size in table_sizes().values())


def test_only_two_images_is_not_enough(references: Path) -> None:
    (references / "3-dia.jpg").unlink()
    assert run_seed("--accounts", "1", "--references", str(references)) != 0
    assert table_sizes()["accounts"] == 0


def test_a_manifest_with_a_missing_frame_stops_before_writing_anything(references: Path, manifest: Path) -> None:
    (manifest.parent / "frames" / "rotate.jpg").unlink()
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) != 0
    assert all(size == 0 for size in table_sizes().values())


def test_a_manifest_line_for_an_account_that_is_not_loaded_is_an_error(references: Path, manifest: Path) -> None:
    assert run_seed("--accounts", "1", "--references", str(references), "--requests", str(manifest)) != 0
    assert table_sizes()["accounts"] == 0


def test_a_verdict_is_needed_for_a_damage_item(references: Path, manifest: Path, tmp_path: Path) -> None:
    line = json.loads(manifest.read_text(encoding="utf-8").splitlines()[0])
    del line["items"][0]["verdict"]
    manifest.write_text(json.dumps(line, ensure_ascii=False) + "\n", encoding="utf-8")
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) != 0
    assert table_sizes()["accounts"] == 0


def test_two_items_of_one_request_cannot_name_the_same_product(references: Path, manifest: Path) -> None:
    lines = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    mixed = next(line for line in lines if line["order_code"] == "MAU-04")
    mixed["items"][1]["product"] = mixed["items"][0]["product"]
    manifest.write_text(json.dumps(mixed, ensure_ascii=False) + "\n", encoding="utf-8")
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) != 0
    assert table_sizes()["accounts"] == 0


@pytest.mark.parametrize("quantity", [0, 100, -1, 1.5, "2", True])
def test_a_bad_quantity_in_the_manifest_is_an_error(references: Path, manifest: Path, quantity: object) -> None:
    line = json.loads(manifest.read_text(encoding="utf-8").splitlines()[0])
    line["items"][0]["quantity"] = quantity
    manifest.write_text(json.dumps(line, ensure_ascii=False) + "\n", encoding="utf-8")
    assert run_seed("--accounts", "5", "--references", str(references), "--requests", str(manifest)) != 0
    assert table_sizes()["accounts"] == 0


def test_not_enough_phones_is_an_error(references: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAL_PHONES", ",".join(PHONES[:2]))
    assert run_seed("--accounts", "5", "--references", str(references)) != 0
    assert table_sizes()["accounts"] == 0


@pytest.mark.parametrize("phones", ["0901000001,09010", "0901000001,0901000001", "+84901000001,0901000002"])
def test_a_bad_phone_list_is_an_error(references: Path, monkeypatch: pytest.MonkeyPatch, phones: str) -> None:
    monkeypatch.setenv("TRIAL_PHONES", phones)
    assert run_seed("--accounts", "2", "--references", str(references)) != 0
    assert table_sizes()["accounts"] == 0


def test_a_short_password_is_an_error(references: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAL_ACCOUNT_PASSWORD", "short")
    assert run_seed("--accounts", "1", "--references", str(references)) != 0
    assert table_sizes()["accounts"] == 0


# ---------------------------------------------------------------------------------------------- output


def test_the_output_has_phone_and_shop_url_and_never_the_password_or_the_key(
    references: Path, manifest: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)  # not DEBUG: botocore's own debug lines quote every reply
    assert run_seed("--accounts", "2", "--references", str(references), "--requests", str(manifest)) == 0
    shown = capsys.readouterr()
    text = shown.out + shown.err + caplog.text
    lines = shown.out.strip().splitlines()
    assert len(lines) == 2
    for k, line in enumerate(lines, start=1):
        assert f"phone=0******00{k} " in line and PHONES[k - 1] not in line
        assert f"shop_url=https://demo.example.net/s/{shop_of(k)}" in line
    for secret in (PASSWORD, TEST_SESSION_KEY, "scrypt$", "tk_seller"):
        assert secret not in text


def test_no_full_phone_number_is_printed(
    references: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    assert run_seed("--accounts", "5", "--references", str(references)) == 0
    shown = capsys.readouterr()
    text = shown.out + shown.err + caplog.text
    for phone in PHONES:
        assert phone not in text
    lines = shown.out.strip().splitlines()
    assert [line.split()[2] for line in lines] == [f"phone=0******{phone[-3:]}" for phone in PHONES]
    assert [line.split()[1] for line in lines] == [f"{k}:" for k in range(1, 6)]


def test_mask_phone_keeps_the_first_digit_and_the_last_three() -> None:
    from scripts import seed_demo

    assert seed_demo.mask_phone("0901000101") == "0******101"


def test_the_script_never_calls_the_network(references: Path) -> None:
    # tests/conftest.py blocks every socket; a run that finishes proves that moto answered every call
    assert run_seed("--accounts", "1", "--references", str(references)) == 0
