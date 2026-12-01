"""The daily limits of C4 (api.md section 2 "Giới hạn tần suất"): per IP, per shop, per shop for images."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import db, rate_limit
from app.ai_client import AiUnavailable, FakeAiClient
from app.errors import request_exists
from tests.capture.helpers import Shop, make_shop, many_lines, submit
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock
from tests.rate_limit.conftest import settings_env
from tests.seller_helpers import call, make_seller

pytestmark = pytest.mark.usefixtures("_moto")

SECONDS_TO_MIDNIGHT = 16 * 60 * 60  # the fake clock starts at 08:00 UTC


def counter(kind: str, scope: str, clock: FakeClock) -> int:
    item = db.get_item("counters", {"counter_key": rate_limit.counter_key(kind, scope, clock.epoch_s)})
    return int(str(item["count"])) if item else 0


def counts(kind: str) -> list[int]:
    """The `count` of every counter of `kind` (`requests`, `sessions`, `images`), sorted."""
    rows = [row for row in db.table("counters").scan()["Items"] if str(row["counter_key"]).startswith(f"{kind}#")]
    return sorted(int(str(row["count"])) for row in rows)


def assert_rate_limited(response: dict[str, Any]) -> None:
    assert response["statusCode"] == 429, response["body"]
    assert error_code(response) == "rate_limited"
    body = json_body(response)
    assert_matches_schema("api_error_response", body)
    assert body["error"]["details"]["retry_after_s"] == SECONDS_TO_MIDNIGHT


def ip(number: int) -> str:
    return f"203.0.113.{number}:4711"


# ------------------------------------------------------------------------------------------ per IP


def test_the_request_after_the_limit_is_429_and_calls_no_model(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, shop: Shop
) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=2)
    assert submit(shop, shop.item_ids[:1])["statusCode"] == 201
    assert submit(shop, shop.item_ids[1:2])["statusCode"] == 201
    assert fake_ai.calls["classify"] == 2
    blocked = submit(shop, shop.item_ids[2:3])
    assert_rate_limited(blocked)
    assert fake_ai.calls["classify"] == 2  # the blocked request called no model
    assert fake_ai.total_calls == 2
    assert len(db.query_by_shop("requests", shop.shop_id)) == 2


def test_another_ip_has_its_own_limit(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=1)
    assert submit(shop, shop.item_ids[:1], viewer=ip(1))["statusCode"] == 201
    assert_rate_limited(submit(shop, shop.item_ids[1:2], viewer=ip(1)))
    assert submit(shop, shop.item_ids[1:2], viewer=ip(2))["statusCode"] == 201


def test_the_default_limit_is_20_requests_per_ip(fake_clock: FakeClock) -> None:
    shop = make_shop(many_lines(10))
    for number in range(10):
        assert submit(shop, shop.item_ids[number : number + 1])["statusCode"] == 201
    other = make_shop(many_lines(10), order_code="DH-AAAAAA")
    for number in range(10):
        assert submit(other, other.item_ids[number : number + 1])["statusCode"] == 201
    third = make_shop(many_lines(1), order_code="DH-BBBBBB")
    assert_rate_limited(submit(third))


def test_two_ipv6_addresses_of_one_64_share_a_counter(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=1)
    assert submit(shop, shop.item_ids[:1], viewer="2001:db8:0:1::1:443")["statusCode"] == 201
    assert_rate_limited(submit(shop, shop.item_ids[1:2], viewer="2001:db8:0:1:aaaa:bbbb:cccc:dddd:443"))
    assert submit(shop, shop.item_ids[1:2], viewer="2001:db8:0:2::1:443")["statusCode"] == 201  # another /64


def test_the_counter_holds_a_hash_and_never_the_address(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    assert submit(shop, shop.item_ids[:1], viewer="198.51.100.77:4711")["statusCode"] == 201
    keys = [str(row["counter_key"]) for row in db.table("counters").scan()["Items"]]
    assert any(key.startswith("requests#") for key in keys)
    assert not any("198.51.100.77" in key for key in keys)


def test_n_concurrent_requests_from_one_ip_create_at_most_n(monkeypatch: pytest.MonkeyPatch) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=3)
    shop = make_shop(many_lines(8))
    lock = threading.Lock()
    real_client = db.dynamodb_client()

    class AtomicClient:
        """Real DynamoDB applies a conditional write to one item atomically. moto does not when threads write at
        once: two `ADD ... IF count < max` both pass the check and the counter goes past the limit (seen in about
        1 of 50 runs). The lock gives moto the atomicity of the real service, as in the C2d handoff test."""

        def __getattr__(self, name: str) -> Any:
            return getattr(real_client, name)

        def update_item(self, **kwargs: Any) -> Any:
            with lock:
                return real_client.update_item(**kwargs)

        def transact_write_items(self, **kwargs: Any) -> Any:
            with lock:
                return real_client.transact_write_items(**kwargs)

    monkeypatch.setattr(db, "dynamodb_client", lambda: AtomicClient())
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda item_id: submit(shop, [item_id]), shop.item_ids))
    codes = [response["statusCode"] for response in responses]
    assert codes.count(201) == 3
    assert codes.count(429) == 5
    assert len(db.query_by_shop("requests", shop.shop_id)) == 3
    assert counts("requests") == [3]


def test_the_counter_starts_again_on_the_next_day(
    monkeypatch: pytest.MonkeyPatch, fake_clock: FakeClock, shop: Shop
) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=1)
    assert submit(shop, shop.item_ids[:1])["statusCode"] == 201
    assert_rate_limited(submit(shop, shop.item_ids[1:2]))
    fake_clock.advance(SECONDS_TO_MIDNIGHT - 1)  # 23:59:59: still the same day
    blocked = submit(shop, shop.item_ids[1:2])
    assert blocked["statusCode"] == 429 and json_body(blocked)["error"]["details"]["retry_after_s"] == 1
    fake_clock.advance(1)  # 00:00:00 the next day
    assert submit(shop, shop.item_ids[1:2])["statusCode"] == 201
    rows = [row for row in db.table("counters").scan()["Items"] if str(row["counter_key"]).startswith("requests#")]
    assert len(rows) == 2  # each day has its own item


def test_the_counter_expires_after_two_days(fake_clock: FakeClock, shop: Shop) -> None:
    assert submit(shop, shop.item_ids[:1])["statusCode"] == 201
    rows = [row for row in db.table("counters").scan()["Items"] if str(row["counter_key"]).startswith("requests#")]
    assert len(rows) == 1
    assert int(str(rows[0]["ttl"])) == fake_clock.epoch_s + 2 * 24 * 60 * 60


# --------------------------------------------------------------------------- the place is given back


def test_ai_unavailable_gives_the_place_back(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, fake_clock: FakeClock, shop: Shop
) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=1)
    fake_ai.fail_next("classify", AiUnavailable("down"))
    failed = submit(shop, shop.item_ids[:1])
    assert failed["statusCode"] == 502 and error_code(failed) == "ai_unavailable"
    assert counts("requests") == [0]
    assert submit(shop, shop.item_ids[:1])["statusCode"] == 201  # the failure did not use the buyer's only place
    assert_rate_limited(submit(shop, shop.item_ids[1:2]))


def test_the_daily_cap_gives_the_place_back(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=1)
    from app import cost

    db.table("counters").put_item(
        Item={"counter_key": cost.counter_key(), "cost_usd_micros": 1_200_000, "llm_calls": 1}
    )
    capped = submit(shop, shop.item_ids[:1])
    assert capped["statusCode"] == 503 and error_code(capped) == "daily_cap_reached"
    assert counts("requests") == [0]
    db.table("counters").delete_item(Key={"counter_key": cost.counter_key()})
    assert submit(shop, shop.item_ids[:1])["statusCode"] == 201


def test_a_lost_write_gives_the_place_back(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    """Two buyers choose the same line at once: the one who loses the conditional write gets `request_exists`."""
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=5)
    from app import buyer_requests

    real_write = buyer_requests._write

    def lose(*args: object, **kwargs: object) -> None:
        raise request_exists()

    monkeypatch.setattr(buyer_requests, "_write", lose)
    lost = submit(shop, shop.item_ids[:1])
    assert lost["statusCode"] == 409 and error_code(lost) == "request_exists"
    monkeypatch.setattr(buyer_requests, "_write", real_write)
    assert counts("requests") == [0]
    assert counts("sessions") == [0]


def test_a_wrong_item_does_not_use_a_place(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=1)
    assert submit(shop, ["not-a-line"])["statusCode"] in (400, 422)
    assert submit(shop, shop.item_ids[:1])["statusCode"] == 201


# ---------------------------------------------------------------------------------------- per shop


def test_sessions_per_shop_are_limited_across_ips(
    monkeypatch: pytest.MonkeyPatch, fake_ai: FakeAiClient, shop: Shop
) -> None:
    settings_env(monkeypatch, RATE_SESSIONS_PER_SHOP_DAY=2)
    assert submit(shop, shop.item_ids[:1], viewer=ip(1))["statusCode"] == 201
    assert submit(shop, shop.item_ids[1:2], viewer=ip(2))["statusCode"] == 201
    blocked = submit(shop, shop.item_ids[2:3], viewer=ip(3))
    assert_rate_limited(blocked)
    assert fake_ai.calls["classify"] == 2  # a shop at its limit is refused before the model is called
    # The refused request gave back the place it took in the per-IP counter.
    assert counts("requests") == [0, 1, 1]


def test_another_shop_has_its_own_session_limit(monkeypatch: pytest.MonkeyPatch, shop: Shop) -> None:
    settings_env(monkeypatch, RATE_SESSIONS_PER_SHOP_DAY=1)
    other = make_shop(many_lines(2), order_code="DH-CCCCCC")
    assert submit(shop, shop.item_ids[:1], viewer=ip(1))["statusCode"] == 201
    assert_rate_limited(submit(shop, shop.item_ids[1:2], viewer=ip(2)))
    assert submit(other, other.item_ids[:1], viewer=ip(3))["statusCode"] == 201


def test_product_images_per_shop_are_limited(monkeypatch: pytest.MonkeyPatch, fake_clock: FakeClock) -> None:
    settings_env(monkeypatch, RATE_IMAGES_PER_SHOP_DAY=2)
    seller = make_seller()
    other = make_seller(phone="0912345678", shop_id=None)
    for _ in range(2):
        assert call("POST", "/api/seller/product-images", cookie=seller.cookie)["statusCode"] == 201
    blocked = call("POST", "/api/seller/product-images", cookie=seller.cookie)
    assert_rate_limited(blocked)
    assert call("POST", "/api/seller/product-images", cookie=other.cookie)["statusCode"] == 201
    fake_clock.advance(SECONDS_TO_MIDNIGHT)
    assert call("POST", "/api/seller/product-images", cookie=seller.cookie)["statusCode"] == 201


def test_a_seller_who_is_not_logged_in_does_not_use_a_place(monkeypatch: pytest.MonkeyPatch) -> None:
    settings_env(monkeypatch, RATE_IMAGES_PER_SHOP_DAY=1)
    seller = make_seller()
    assert call("POST", "/api/seller/product-images")["statusCode"] == 401
    assert call("POST", "/api/seller/product-images", cookie=seller.cookie)["statusCode"] == 201


# ----------------------------------------------------------------------------------------- units


def test_retry_after_is_the_time_to_midnight_utc() -> None:
    midnight = 1_795_000_000 - 1_795_000_000 % 86_400
    assert rate_limit.retry_after_s(midnight) == 86_400
    assert rate_limit.retry_after_s(midnight + 86_399) == 1
    assert rate_limit.counter_key("images", "shop", midnight) != rate_limit.counter_key("images", "shop", midnight - 1)


def test_a_place_is_never_given_back_below_zero(fake_clock: FakeClock) -> None:
    holds = rate_limit.Holds()
    holds.reserve(rate_limit.IMAGES, "s1", 5)
    rate_limit._release(rate_limit.IMAGES, "s1", fake_clock.epoch_s)
    holds.release_all()  # the second give-back finds 0
    assert counter(rate_limit.IMAGES, "s1", fake_clock) == 0
    rate_limit._release(rate_limit.IMAGES, "nobody", fake_clock.epoch_s)  # no item: nothing is created
    assert (
        db.get_item("counters", {"counter_key": rate_limit.counter_key("images", "nobody", fake_clock.epoch_s)}) is None
    )


def test_the_limits_are_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings

    settings = get_settings()
    assert (
        settings.rate_requests_per_ip_day,
        settings.rate_sessions_per_shop_day,
        settings.rate_images_per_shop_day,
    ) == (
        20,
        40,
        60,
    )
    settings_env(monkeypatch, RATE_REQUESTS_PER_IP_DAY=7, RATE_SESSIONS_PER_SHOP_DAY=8, RATE_IMAGES_PER_SHOP_DAY=9)
    settings = get_settings()
    assert (
        settings.rate_requests_per_ip_day,
        settings.rate_sessions_per_shop_day,
        settings.rate_images_per_shop_day,
    ) == (
        7,
        8,
        9,
    )
