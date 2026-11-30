"""Endpoints 22 and 23 and `409 session_moved` (api.md "Chuyển thiết bị", data.md `handoffs`)."""

from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import db
from app.handoff import hash_token
from tests.capture.helpers import (
    Started,
    buyer_call,
    complete,
    cookie_of,
    get_session,
    make_shop,
    many_lines,
    next_beat,
    put_frames,
    session_row,
    start,
    upload_urls,
)
from tests.contract_schema import assert_matches_schema
from tests.events import error_code, json_body
from tests.fake_clock import FakeClock

pytestmark = pytest.mark.usefixtures("_moto")


@pytest.fixture
def desktop() -> Started:
    return start(make_shop(many_lines(1)))


def create(started: Started, cookie: str | None = None) -> dict[str, Any]:
    return buyer_call("POST", "/api/buyer/session/handoff", cookie=started.cookie if cookie is None else cookie)


def token_of(response: dict[str, Any]) -> str:
    url = json_body(response)["handoff_url"]
    assert "/h#" in url
    return str(url.split("#", 1)[1])


def redeem(token: str) -> dict[str, Any]:
    return buyer_call("POST", "/api/buyer/handoff/redeem", body={"token": token})


def phone_of(desktop: Started, response: dict[str, Any]) -> Started:
    return Started(desktop.shop, desktop.request_id, cookie_of(response))


def moved(desktop: Started) -> Started:
    """Create a token on the computer, trade it on the phone, and return the phone's side."""
    response = redeem(token_of(create(desktop)))
    assert response["statusCode"] == 200, response["body"]
    return phone_of(desktop, response)


# ------------------------------------------------------------------------------------------ the flow


def test_the_phone_takes_over_and_plays_a_beat(desktop: Started) -> None:
    created = create(desktop)
    assert created["statusCode"] == 201
    body = json_body(created)
    assert_matches_schema("handoff_created", body)
    token = token_of(created)
    assert len(token) == 43
    assert body["handoff_url"] == f"http://localhost:5173/h#{token}"
    assert body["expires_at"].startswith("2026-11-29T08:10:00")

    redeemed = redeem(token)
    assert redeemed["statusCode"] == 200
    assert_matches_schema("buyer_session", json_body(redeemed))
    phone = phone_of(desktop, redeemed)
    assert phone.cookie != desktop.cookie
    assert "HttpOnly" in redeemed["cookies"][0] and "Path=/api/buyer" in redeemed["cookies"][0]

    shown = next_beat(phone)
    assert shown["statusCode"] == 200, shown["body"]
    view = json_body(shown)
    assert upload_urls(phone, view["index"])["statusCode"] == 200
    put_frames(phone, view["index"], view["attempt"])
    done = complete(phone, view["index"], view["attempt"])
    assert done["statusCode"] == 200, done["body"]
    assert json_body(done)["next"] == "next_beat"


def test_redeeming_keeps_the_session_and_its_clock(desktop: Started, fake_clock: FakeClock) -> None:
    before = session_row(desktop)
    fake_clock.advance(60)
    phone = moved(desktop)
    after = session_row(desktop)
    assert after["device_nonce"] != before["device_nonce"]
    assert after["rev"] == before["rev"] + 1
    assert after["expires_at"] == before["expires_at"] and after["beats"] == before["beats"]
    assert json_body(get_session(phone))["capture_expires_at"].startswith("2026-11-29T08:30:00")


def test_a_beat_that_is_running_goes_on_after_the_move(desktop: Started) -> None:
    shown = json_body(next_beat(desktop))
    phone = moved(desktop)
    again = json_body(next_beat(phone))
    assert again["deadline_at"] == shown["deadline_at"] and again["attempt"] == shown["attempt"]


def test_the_move_is_written_to_the_audit_log(desktop: Started) -> None:
    moved(desktop)
    rows = db.table("audit_log").query(
        KeyConditionExpression="request_id = :r", ExpressionAttributeValues={":r": desktop.request_id}
    )["Items"]
    assert [row["action"] for row in rows].count("handoff_redeemed") == 1


# -------------------------------------------------------------------------------------- session_moved


def test_the_old_cookie_gets_session_moved_everywhere(desktop: Started) -> None:
    phone = moved(desktop)
    old = desktop
    calls = [
        get_session(old),
        create(old),
        next_beat(old),
        upload_urls(old, 1),
        complete(old, 1, 1),
    ]
    for response in calls:
        assert response["statusCode"] == 409, response["body"]
        assert error_code(response) == "session_moved"
        assert_matches_schema("api_error_response", json_body(response))
    assert get_session(phone)["statusCode"] == 200  # the new cookie is fine
    assert next_beat(phone)["statusCode"] == 200


def test_a_reopened_request_beats_session_moved(desktop: Started) -> None:
    phone = moved(desktop)
    db.table("requests").update_item(
        Key={"shop_id": desktop.shop.shop_id, "request_id": desktop.request_id},
        UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": "reopened"},
    )
    for side in (desktop, phone, desktop):
        response = get_session(side)
        assert response["statusCode"] == 410, response["body"]
        assert error_code(response) == "session_expired"
    assert next_beat(desktop)["statusCode"] == 410
    assert next_beat(phone)["statusCode"] == 410


def test_the_phone_can_move_the_session_back(desktop: Started) -> None:
    phone = moved(desktop)
    back = moved(Started(desktop.shop, desktop.request_id, phone.cookie))
    assert get_session(back)["statusCode"] == 200
    assert get_session(phone)["statusCode"] == 409
    assert get_session(desktop)["statusCode"] == 409


# ------------------------------------------------------------------------------------ bad tokens


def test_a_token_works_once(desktop: Started) -> None:
    token = token_of(create(desktop))
    assert redeem(token)["statusCode"] == 200
    second = redeem(token)
    assert second["statusCode"] == 410 and error_code(second) == "handoff_invalid"


def test_a_wrong_token_is_invalid(desktop: Started) -> None:
    create(desktop)
    response = redeem("A" * 43)
    assert response["statusCode"] == 410 and error_code(response) == "handoff_invalid"
    assert session_row(desktop)["rev"] == 0  # nothing changed


def test_a_token_older_than_ten_minutes_is_invalid(desktop: Started, fake_clock: FakeClock) -> None:
    token = token_of(create(desktop))
    fake_clock.advance(10 * 60 + 1)
    response = redeem(token)
    assert response["statusCode"] == 410 and error_code(response) == "handoff_invalid"
    assert get_session(desktop)["statusCode"] == 200  # the computer still holds the session


def test_a_token_is_good_until_its_last_second(desktop: Started, fake_clock: FakeClock) -> None:
    token = token_of(create(desktop))
    fake_clock.advance(10 * 60 - 1)
    assert redeem(token)["statusCode"] == 200


def test_a_malformed_token_is_a_validation_error(desktop: Started) -> None:
    response = redeem("short")
    assert response["statusCode"] == 400 and error_code(response) == "validation_failed"


def test_redeeming_needs_no_cookie_and_ignores_one(desktop: Started) -> None:
    token = token_of(create(desktop))
    response = buyer_call("POST", "/api/buyer/handoff/redeem", body={"token": token}, cookie="not-a-real-cookie")
    assert response["statusCode"] == 200


# ------------------------------------------------------------------------------- the session's state


def test_creating_needs_a_cookie() -> None:
    response = buyer_call("POST", "/api/buyer/session/handoff")
    assert response["statusCode"] == 401


def test_a_token_for_a_session_that_ran_out_is_expired(desktop: Started, fake_clock: FakeClock) -> None:
    token = token_of(create(desktop))
    fake_clock.advance(31 * 60)
    # the token itself is past its 10 minutes too, so it is the handoff that is refused first
    assert error_code(redeem(token)) == "handoff_invalid"
    assert error_code(create(desktop)) == "session_expired"


def test_a_session_that_expires_while_the_token_is_fresh_is_expired(fake_clock: FakeClock) -> None:
    desktop = start(make_shop(many_lines(1)))
    fake_clock.advance(28 * 60)
    token = token_of(create(desktop))
    fake_clock.advance(5 * 60)
    response = redeem(token)
    assert response["statusCode"] == 410 and error_code(response) == "session_expired"


def test_a_finished_session_cannot_be_moved(desktop: Started) -> None:
    from tests.capture.helpers import play_all

    token = token_of(create(desktop))
    play_all(desktop)
    response = create(desktop)
    assert response["statusCode"] == 409 and error_code(response) == "session_complete"
    response = redeem(token)
    assert response["statusCode"] == 409 and error_code(response) == "session_complete"


# ----------------------------------------------------------------------------------- at the same time


def test_two_trades_of_one_token_at_once_give_one_winner(desktop: Started, monkeypatch: pytest.MonkeyPatch) -> None:
    token = token_of(create(desktop))
    barrier = threading.Barrier(2)
    lock = threading.Lock()
    real_client = db.dynamodb_client()

    class AtomicClient:
        """Real DynamoDB runs transactions one at a time per item; moto's rollback of a cancelled transaction
        restores a snapshot and so wipes a concurrent one. The lock gives moto the atomicity of the real service."""

        def __getattr__(self, name: str) -> Any:
            return getattr(real_client, name)

        def transact_write_items(self, **kwargs: Any) -> Any:
            with lock:
                return real_client.transact_write_items(**kwargs)

    monkeypatch.setattr(db, "dynamodb_client", lambda: AtomicClient())

    def trade() -> dict[str, Any]:
        barrier.wait()
        return redeem(token)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in [pool.submit(trade), pool.submit(trade)]]
    codes = sorted(result["statusCode"] for result in results)
    assert codes == [200, 410]
    loser = next(result for result in results if result["statusCode"] == 410)
    assert error_code(loser) == "handoff_invalid"
    assert session_row(desktop)["rev"] == 1  # one change only


def test_a_session_write_in_between_does_not_lose_the_trade(desktop: Started, monkeypatch: pytest.MonkeyPatch) -> None:
    """The session's `rev` moves between the read and the write: the trade reads again and still succeeds."""
    token = token_of(create(desktop))
    real = db.get_item
    bumped = {"done": False}

    def get_item(name: Any, key: Any, **kwargs: Any) -> Any:
        found = real(name, key, **kwargs)
        if name == "capture_sessions" and not bumped["done"]:
            bumped["done"] = True
            db.table("capture_sessions").update_item(
                Key={"request_id": desktop.request_id},
                UpdateExpression="SET rev = rev + :one",
                ExpressionAttributeValues={":one": 1},
            )
        return found

    monkeypatch.setattr(db, "get_item", get_item)
    assert redeem(token)["statusCode"] == 200


# ------------------------------------------------------------------------------------ no raw token


def test_the_token_is_stored_only_as_a_hash(desktop: Started) -> None:
    token = token_of(create(desktop))
    items = db.table("handoffs").scan()["Items"]
    assert len(items) == 1
    item = items[0]
    assert set(item) == {"token_hash", "request_id", "shop_id", "expires_at", "ttl"}
    assert item["token_hash"] == hash_token(token) and len(str(item["token_hash"])) == 64
    assert token not in json.dumps(item, default=str)
    redeem(token)
    item = db.table("handoffs").scan()["Items"][0]
    assert set(item) == {"token_hash", "request_id", "shop_id", "expires_at", "ttl", "used_at"}


def test_the_token_is_not_in_logs_errors_or_the_audit_log(desktop: Started, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    token = token_of(create(desktop))
    responses = [redeem(token), redeem(token), redeem("B" * 43), get_session(desktop)]
    for response in responses:
        assert token not in json.dumps(response["body"])
    assert token not in caplog.text
    audit = db.table("audit_log").scan()["Items"]
    assert token not in json.dumps(audit, default=str)
    assert all(
        token not in json.dumps(item, default=str)
        for table in ("requests", "capture_sessions")
        for item in db.table(table).scan()["Items"]
    )
